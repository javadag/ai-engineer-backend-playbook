from datetime import datetime, timezone
from pgvector.sqlalchemy import Vector
from sqlmodel import Column, Field, SQLModel


class ClinicKnowledgeBase(SQLModel):
    category: str = Field(default="general",
                          index=True,
                          description="Knowledge category (e.g. 'services', 'insurance', 'billing', 'hours', 'policies')")
    title: str = Field(index=True, description="Title or summary question of the knowledge entry")
    content: str = Field(description="Detailed knowledge text")
    tags: str | None = Field(default=None, index=True, description="Comma-separated keywords")
    source: str | None = Field(default=None, description="Source file or origin (e.g., 'clinic_policy.md')")
    is_active: bool = Field(default=True, index=True, description="Whether this entry is currently active")


class ClinicKnowledge(ClinicKnowledgeBase, table=True):
    id: int | None = Field(default=None, primary_key=True)

    # Store 1536-dimensional vector for text-embedding-3-small
    embedding: list[float] | None = Field(default=None, sa_column=Column(Vector(1536), nullable=True))

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ClinicKnowledgeCreate(ClinicKnowledgeBase):
    pass


class ClinicKnowledgeRead(ClinicKnowledgeBase):
    id: int
    created_at: datetime
    updated_at: datetime
    # Note: We omit `embedding` here so we don't send 1536 numbers in every standard JSON response


class ClinicKnowledgeSearchResult(ClinicKnowledgeRead):
    similarity_score: float | None = None


class ClinicKnowledgeUpdate(SQLModel):
    category: str | None = None
    title: str | None = None
    content: str | None = None
    tags: str | None = None
    source: str | None = None
    is_active: bool | None = None
