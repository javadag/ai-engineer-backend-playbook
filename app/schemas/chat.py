from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(description="The user's latest input message", examples=["What is your late cancellation fee?"])
    session_id: str | None = Field(
        default=None,
        description=(
            "OPTIONAL - conversation id, like a cart id. Do NOT invent one: omit this "
            "entirely on the first message, then echo back the session_id returned in "
            "each response to keep chatting in the same conversation. Guests need nothing here."
        ),
    )
    user_id: str | None = Field(
        default=None,
        description=(
            "OPTIONAL - your app's logged-in user id, used only for analytics grouping "
            "in Langfuse. Leave unset for guests."
        ),
    )


class ChatResponse(BaseModel):
    reply: str = Field(..., description="The AI Receptionist response")
    handled_by: str | None = Field(default=None, description="Sub-agent that handled the request (faq_agent, booking_agent, etc.)")
    session_id: str | None = Field(default=None, description="Conversation identifier; send it back to continue this conversation.")
    traced: bool = Field(default=False, description="Whether this invocation was traced with Langfuse.")
