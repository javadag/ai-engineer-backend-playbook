from fastapi import APIRouter, HTTPException, Query, status
from langchain_core.messages import HumanMessage
from sqlmodel import Session, col, select

from app.agent.graph import agent_graph
from app.api.deps import SessionDep
from app.core.config import settings
from app.core.observability import agent_callbacks, agent_trace_context, trace_enabled
from app.models.conversation import Conversation, ConversationMessage, ConversationRead, MessageRead
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat_history_service import (
    append_message,
    get_conversation_by_session,
    get_or_create_conversation,
    load_turns,
    trim_to_window,
    turns_to_langchain_messages,
)

router = APIRouter(prefix="/chat", tags=["AI Receptionist Chat"])


@router.post("/", response_model=ChatResponse)
def chat_with_receptionist(request: ChatRequest, session: SessionDep):
    """
    Chat with the multi-agent AI clinic receptionist.

    Conversation history is stored server-side: send only the new message plus
    the `session_id` from your previous response (omit it to start a new
    conversation). Only the most recent CHAT_HISTORY_WINDOW messages are sent
    to the LLM, so long conversations never blow up the context window.
    """
    conversation = get_or_create_conversation(session, request.session_id)

    # 1. Build LLM context: stored history (windowed) + the new message.
    prior_turns = load_turns(session, conversation.id)  # type: ignore[arg-type]
    window = turns_to_langchain_messages(trim_to_window(prior_turns, settings.CHAT_HISTORY_WINDOW))
    messages = [*window, HumanMessage(content=request.message)]

    # 2. Persist the user's turn before generating (never lose input).
    append_message(session, conversation.id, "user", request.message)  # type: ignore[arg-type]

    callbacks = agent_callbacks()

    # 3. Run the graph inside a Langfuse trace context; all spans inherit
    #    session/user attributes and group under this conversation.
    with agent_trace_context(session_id=conversation.session_id, user_id=request.user_id):
        result_state = agent_graph.invoke(
            {
                "messages": messages,
                "active_agent": None,
            },
            config={"callbacks": callbacks},
        )

    last_message = result_state["messages"][-1]
    reply_text = last_message.content if hasattr(last_message, "content") else str(last_message)

    # 4. Persist the assistant's turn.
    append_message(session, conversation.id, "assistant", reply_text)  # type: ignore[arg-type]

    return ChatResponse(
        reply=reply_text,
        handled_by=result_state.get("active_agent"),
        session_id=conversation.session_id,
        traced=trace_enabled(),
    )


@router.get("/conversations", response_model=list[ConversationRead])
def list_conversations(
    session: SessionDep,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
):
    """List conversations, most recently active first (e.g. for a sidebar)."""
    statement = select(Conversation).order_by(col(Conversation.updated_at).desc())
    statement = statement.offset(offset).limit(limit)
    return session.exec(statement).all()


def _get_conversation_or_404(db: Session, session_id: str) -> Conversation:
    conversation = get_conversation_by_session(db, session_id)
    if not conversation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation with session_id {session_id!r} not found",
        )
    return conversation


@router.get("/conversations/{session_id}", response_model=list[MessageRead])
def get_transcript(
    session_id: str,
    session: SessionDep,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
):
    """Full message transcript of one conversation, oldest first."""
    conversation = _get_conversation_or_404(session, session_id)
    statement = (
        select(ConversationMessage)
        .where(col(ConversationMessage.conversation_id) == conversation.id)
        .order_by(col(ConversationMessage.id).asc())
        .offset(offset)
        .limit(limit)
    )
    return session.exec(statement).all()
