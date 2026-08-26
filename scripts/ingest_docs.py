import re
from pathlib import Path
from pypdf import PdfReader
from sqlmodel import Session, select
from app.core.database import engine, init_db
from app.models.knowledge import ClinicKnowledge
from app.services.embeddings import get_embeddings_batch


def extract_text_from_pdf(file_path: Path) -> str:
    reader = PdfReader(str(file_path))

    pages = [p.extract_text() for p in reader.pages]
    return "\n\n".join(filter(None, pages))


def extract_text_from_markdown(md_path: Path) -> str:
    return md_path.read_text(encoding="utf-8")


def chunk_text(text: str, max_words: int = 300) -> list[str]:
    """
    Split document into logical chunks by Markdown headers or paragraphs.
    Preserves markdown structure for high-precision retrieval.
    """
    # 1. Normalize line endings without deleting newlines
    normalized = text.replace("\r\n", "\n")

    # 2. Split by Markdown headers
    sections = re.split(r'(?=\n##\s+)', normalized)

    chunks = []
    for section in sections:
        clean_section = section.strip()
        if not clean_section:
            continue

        # If a single section is very long, split it by paragraphs
        if len(clean_section.split()) > max_words:
            paragraphs = [p.strip() for p in clean_section.split("\n\n") if p.strip()]
            chunks.extend(paragraphs)
        else:
            chunks.append(clean_section)

    return chunks


def ingest_document(file_path: str | Path, category: str = "policies") -> int:
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    # 1. Extract text
    if path.suffix.lower() == ".pdf":
        raw_text = extract_text_from_pdf(path)
    else:
        raw_text = extract_text_from_markdown(path)

    # 2. Chunk text
    chunks = chunk_text(raw_text)
    if not chunks:
        print(f"No text extracted from {path.name}")
        return 0
    print(f"📄 Processing '{path.name}' -> {len(chunks)} chunks...")

    # 3. Generate embeddings in batch
    embeddings = get_embeddings_batch(chunks)

    # 4. Save to Database
    with Session(engine) as session:
        existing = session.exec(select(ClinicKnowledge).where(ClinicKnowledge.source == path.name)).all()
        for old in existing:
            session.delete(old)
        session.commit()
        for idx, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            # First line as title summary
            title_match = chunk.split("\n")[0][:80].strip("#* ")
            title = title_match if title_match else f"{path.stem} (Part {idx + 1})"
            knowledge_entry = ClinicKnowledge(
                category=category,
                title=title,
                content=chunk,
                source=path.name,
                tags=f"{path.stem}, chunk-{idx + 1}",
                embedding=embedding,
                is_active=True,
            )
            session.add(knowledge_entry)

        session.commit()
        print(f"✅ Successfully ingested {len(chunks)} chunks from '{path.name}' into PostgreSQL!")
        return len(chunks)


if __name__ == "__main__":
    init_db()

    # Example usage: create a data folder and run ingestion
    docs_dir = Path("data/documents")
    docs_dir.mkdir(parents=True, exist_ok=True)

    for doc in docs_dir.glob("*.*"):
        if doc.suffix.lower() in [".md", ".txt", ".pdf"]:
            ingest_document(doc, category="policies")
