from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Query, status
from sqlmodel import col, or_, select

from app.api.deps import SessionDep
from app.models.knowledge import (
    ClinicKnowledge,
    ClinicKnowledgeCreate,
    ClinicKnowledgeRead,
    ClinicKnowledgeSearchResult,
    ClinicKnowledgeUpdate,
)
from app.services.embeddings import get_embedding
from app.services.knowledge_service import semantic_search

router = APIRouter(prefix="/knowledge", tags=["Clinic Knowledge Base"])


@router.post("/", response_model=ClinicKnowledgeRead, status_code=status.HTTP_201_CREATED)
def create_knowledge_item(item_in: ClinicKnowledgeCreate, session: SessionDep):
    """Add a new clinic knowledge item and automatically generate its vector embedding."""
    item = ClinicKnowledge.model_validate(item_in)

    # Generate embedding from title + content
    text_to_embed = f"{item.title}\n{item.content}"
    item.embedding = get_embedding(text_to_embed)

    session.add(item)
    session.commit()
    session.refresh(item)
    return item


@router.get("/search", response_model=list[ClinicKnowledgeSearchResult])
def search_knowledge_items(
        session: SessionDep,
        query: str = Query(..., description="Natural language question or query (e.g. 'What is the late cancellation fee?')"),
        category: str | None = Query(default=None, description="Optional filter by category"),
        limit: int = Query(default=5, ge=1, le=20, description="Max number of chunks to return"),
        min_similarity: float = Query(default=0.2, ge=0.0, le=1.0, description="Minimum similarity threshold (0.0 to 1.0)"),
):
    """Semantic vector search using pgvector cosine similarity."""
    # 1. Convert user's question into an embedding vector
    query_vector = get_embedding(query)

    # 2. Nearest-neighbour search (similarity = 1 - cosine_distance)
    hits = semantic_search(session, query_vector, limit=limit, category=category)

    # 3. Format results with similarity score
    search_results = []
    for hit in hits:
        if hit.similarity_score >= min_similarity:
            data = hit.item.model_dump()
            data["similarity_score"] = round(hit.similarity_score, 4)
            search_results.append(ClinicKnowledgeSearchResult(**data))

    return search_results


@router.get("/", response_model=list[ClinicKnowledgeRead])
def list_knowledge_items(
        session: SessionDep,
        category: str | None = Query(default=None, description="Filter by category"),
        query: str | None = Query(default=None, description="Keyword search across title, content, and tags"),
        is_active: bool | None = Query(default=True, description="Filter by active status"),
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=100),
):
    """Search and retrieve clinic knowledge entries via traditional filters/keywords."""
    statement = select(ClinicKnowledge)

    if category:
        statement = statement.where(col(ClinicKnowledge.category).ilike(category))
    if is_active is not None:
        statement = statement.where(ClinicKnowledge.is_active == is_active)
    if query:
        search_pattern = f"%{query}%"
        statement = statement.where(
            or_(
                col(ClinicKnowledge.title).ilike(search_pattern),
                col(ClinicKnowledge.content).ilike(search_pattern),
                col(ClinicKnowledge.tags).ilike(search_pattern),
            ))

    statement = statement.order_by(col(ClinicKnowledge.category).asc(), col(ClinicKnowledge.id).asc()).offset(offset).limit(limit)
    return session.exec(statement).all()


@router.get("/{item_id}", response_model=ClinicKnowledgeRead)
def get_knowledge_item(item_id: int, session: SessionDep):
    """Get a specific knowledge item by ID."""
    item = session.get(ClinicKnowledge, item_id)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Knowledge entry with ID {item_id} not found",
        )
    return item


@router.patch("/{item_id}", response_model=ClinicKnowledgeRead)
def update_knowledge_item(
    item_id: int,
    item_update: ClinicKnowledgeUpdate,
    session: SessionDep,
):
    """Update a clinic knowledge base entry and refresh its vector embedding if needed."""
    item = session.get(ClinicKnowledge, item_id)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Knowledge entry with ID {item_id} not found",
        )

    update_data = item_update.model_dump(exclude_unset=True)
    update_data["updated_at"] = datetime.now(timezone.utc)
    item.sqlmodel_update(update_data)

    # If title or content changed, recompute embedding
    if "title" in update_data or "content" in update_data:
        text_to_embed = f"{item.title}\n{item.content}"
        item.embedding = get_embedding(text_to_embed)

    session.add(item)
    session.commit()
    session.refresh(item)
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_knowledge_item(item_id: int, session: SessionDep):
    """Remove a knowledge entry."""
    item = session.get(ClinicKnowledge, item_id)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Knowledge entry with ID {item_id} not found",
        )
    session.delete(item)
    session.commit()
    return None
