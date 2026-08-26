"""Semantic (pgvector) search over the clinic knowledge base.

Shared by the /knowledge/search API endpoint and the agent's
`search_clinic_knowledge` tool so retrieval logic lives in one place.
"""

from dataclasses import dataclass

from sqlalchemy import func, literal
from sqlmodel import Session, col, select
from pgvector.sqlalchemy import Vector

from app.models.knowledge import ClinicKnowledge


@dataclass(frozen=True)
class KnowledgeHit:
    item: ClinicKnowledge
    similarity_score: float


def semantic_search(
    session: Session,
    query_vector: list[float],
    limit: int = 3,
    category: str | None = None,
) -> list[KnowledgeHit]:
    """Nearest-neighbour search over active, embedded knowledge entries.

    pgvector cosine_distance ranges 0 (identical) to 2 (opposite), so
    similarity = 1 - distance (closer to 1.0 means more relevant).
    """
    distance_expr = func.cosine_distance(
        col(ClinicKnowledge.embedding), literal(query_vector, type_=Vector(1536))
    )

    statement = select(ClinicKnowledge, (1 - distance_expr).label("similarity_score")).where(
        col(ClinicKnowledge.is_active).is_(True),
        col(ClinicKnowledge.embedding).is_not(None),
    )
    if category:
        statement = statement.where(col(ClinicKnowledge.category).ilike(category))

    statement = statement.order_by(distance_expr.asc()).limit(limit)

    return [
        KnowledgeHit(item=item, similarity_score=float(score))
        for item, score in session.exec(statement).all()
    ]
