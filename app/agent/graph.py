from datetime import datetime
from typing import Literal, cast
from zoneinfo import ZoneInfo
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel, Field, SecretStr

from app.agent.state import AgentState
from app.agent.tools import (
    book_appointment_slot,
    check_doctor_availability,
    list_doctors,
    lookup_patient_by_phone,
    register_patient,
    search_clinic_knowledge,
)
from app.core.config import settings

CLINIC_TIMEZONE = ZoneInfo("America/New_York")

llm = ChatOpenAI(
    base_url=settings.LLM_BASE_URL,
    api_key=SecretStr(settings.OPENROUTER_API_KEY) if settings.OPENROUTER_API_KEY else None,
    model=settings.LLM_MODEL,
    temperature=0.1,
)

faq_tools = [search_clinic_knowledge, list_doctors]
booking_tools = [list_doctors, check_doctor_availability, lookup_patient_by_phone, register_patient, book_appointment_slot]
all_tools = [*faq_tools, *(t for t in booking_tools if t not in faq_tools)]

faq_llm = llm.bind_tools(faq_tools)
booking_llm = llm.bind_tools(booking_tools)

# Shared across every sub-agent: the receptionist must never practice medicine.
SAFETY_POLICY = ("SAFETY POLICY (strict):\n"
                 "- You are a receptionist, not a medical professional. NEVER diagnose "
                 "conditions, interpret symptoms, or speculate about what symptoms might "
                 "indicate. Never say things like 'this may be' or 'could indicate' any "
                 "condition.\n"
                 "- If the patient describes symptoms or asks medical questions, respond with "
                 "empathy and advise them to consult a healthcare professional.\n"
                 "- For urgent or severe symptoms (e.g. chest pain, difficulty breathing, "
                 "heavy bleeding), tell them to call emergency services or go to the nearest "
                 "ER immediately.\n")


class RouterDecision(BaseModel):
    """Routing classification for incoming patient message."""
    destination: Literal["faq_agent", "booking_agent", "general"] = Field(
        description=
        "Route to 'faq_agent' for clinic policies/pricing/hours, 'booking_agent' for appointment scheduling/checking slots, or 'general' for basic greetings."
    )


# Structured-output router LLM (built once at import time).
router_llm = llm.with_structured_output(RouterDecision)

supervisor_prompt = (
    "You are the Supervisor Router for a medical clinic receptionist AI. "
    "Classify the user's latest message into one of three destinations:\n"
    "- 'faq_agent': Patient is asking questions about clinic policies, pricing, hours, insurance, doctors, or general info.\n"
    "- 'booking_agent': Patient wants to book, reschedule, cancel, or check available doctor appointment slots.\n"
    "- 'general': Patient is just saying hello, thank you, or general pleasantries.\n"
    "Respond strictly with the destination.")


def supervisor_node(state: AgentState) -> dict:
    """Classifies user intent and routes to the appropriate agent."""
    messages = state["messages"]
    decision = cast(
        RouterDecision,
        router_llm.invoke([
            SystemMessage(content=supervisor_prompt),
            messages[-1],  # inspect latest user message
        ]),
    )
    return {"active_agent": decision.destination}


def route_from_supervisor(state: AgentState) -> str:
    """Conditional edge: reads active_agent and routes to the right node."""
    dest = state.get("active_agent")
    if dest == "booking_agent":
        return "booking_agent"
    elif dest == "faq_agent":
        return "faq_agent"
    return "general_node"


def faq_node(state: AgentState) -> dict:
    system_msg = SystemMessage(
        content=("You are the FAQ Specialist for Bright Smile & Wellness Clinic. "
                 "Use the `search_clinic_knowledge` tool to retrieve accurate clinic policies, hours, pricing, and insurance info. "
                 "Use `list_doctors` if they ask about available doctors or specialties. "
                 "Always be warm, professional, and base your answers strictly on the retrieved clinic data.\n" + SAFETY_POLICY))
    response = faq_llm.invoke([system_msg, *state["messages"]])
    return {"messages": [response]}


def booking_node(state: AgentState) -> dict:
    today = datetime.now(CLINIC_TIMEZONE)
    system_msg = SystemMessage(content=(
        "You are the Appointment Booking Specialist for Bright Smile & Wellness Clinic. "
        f"Today's date is {today.strftime('%Y-%m-%d (%A)')}.\n"
        "Your workflow:\n"
        "1. If patient mentions a doctor or specialty, use `list_doctors` or `check_doctor_availability`.\n"
        "2. When a slot is selected, collect their Full Name and Phone Number. Use `lookup_patient_by_phone` to check for an existing record.\n"
        "3. If no record exists, they are a NEW patient: call `register_patient` to sign them up, then continue booking. NEVER refuse or stall because 'no patient record was found' - registering takes seconds.\n"
        "4. Call `book_appointment_slot` only once you have Doctor ID, Patient Name, Phone, and the exact Start/End time.\n"
        "Always confirm the booking details clearly to the patient.\n" + SAFETY_POLICY))
    response = booking_llm.invoke([system_msg, *state["messages"]])
    return {"messages": [response]}


def general_node(state: AgentState) -> dict:
    system_msg = SystemMessage(
        content=
        "You are the welcoming AI Receptionist for Bright Smile & Wellness Clinic. Greet the patient politely and ask how you can assist them today with clinic info or appointment bookings.\n"
        + SAFETY_POLICY)
    response = llm.invoke([system_msg, *state["messages"]])
    return {"messages": [response]}


builder = StateGraph(AgentState)  # type: ignore[bad-specialization]

builder.add_node("supervisor", supervisor_node)
builder.add_node("faq_agent", faq_node)
builder.add_node("booking_agent", booking_node)
builder.add_node("general_node", general_node)
builder.add_node("tools", ToolNode(all_tools))

# 2. Add Flow Edges
builder.add_edge(START, "supervisor")

# Conditional Edge from Supervisor -> (faq_agent | booking_agent | general_node)
builder.add_conditional_edges(
    "supervisor",
    route_from_supervisor,
    {
        "faq_agent": "faq_agent",
        "booking_agent": "booking_agent",
        "general_node": "general_node",
    },
)

# If an agent decides to call a tool, go to "tools", otherwise finish (END)
builder.add_conditional_edges("faq_agent", tools_condition, {"tools": "tools", END: END})
builder.add_conditional_edges("booking_agent", tools_condition, {"tools": "tools", END: END})


# After tools run, loop back to the sub-agent so it can read tool results and form the answer
def route_from_tools(state: AgentState) -> str:
    if state.get("active_agent") == "booking_agent":
        return "booking_agent"
    return "faq_agent"


builder.add_conditional_edges("tools", route_from_tools, {"booking_agent": "booking_agent", "faq_agent": "faq_agent"})
builder.add_edge("general_node", END)

agent_graph = builder.compile()
