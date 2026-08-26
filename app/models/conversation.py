from datetime import UTC, datetime

from sqlmodel import Field, Relationship, SQLModel


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Conversation(SQLModel, table=True):
    """One chat session with the AI receptionist (server-side history)."""

    id: int | None = Field(default=None, primary_key=True)
    # Public identifier shared with clients and used as the Langfuse session id.
    session_id: str = Field(unique=True, index=True)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    messages: list["ConversationMessage"] = Relationship(back_populates="conversation")


class ConversationMessage(SQLModel, table=True):
    """A single turn ("user" or "assistant") inside a conversation."""

    id: int | None = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversation.id", index=True)
    role: str = Field(description="'user' or 'assistant'")
    content: str
    created_at: datetime = Field(default_factory=_utcnow)

    conversation: Conversation = Relationship(back_populates="messages")


# --- API DTOs ---


class MessageRead(SQLModel):
    id: int
    role: str
    content: str
    created_at: datetime


class ConversationRead(SQLModel):
    id: int
    session_id: str
    created_at: datetime
    updated_at: datetime
