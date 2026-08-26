from openai import OpenAI
from app.core.config import settings

# Initialize OpenAI client with OpenRouter endpoint
client = OpenAI(
    base_url=settings.LLM_BASE_URL,
    api_key=settings.OPENROUTER_API_KEY,
)

EMBEDDING_MODEL = settings.EMBEDDING_MODEL


def get_embedding(text: str) -> list[float]:
    """Generate a 1536-dimensional vector embedding for a given text."""
    # Clean newlines to improve embedding accuracy
    clean_text = text.replace("\n", " ")

    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=clean_text,
    )
    return response.data[0].embedding


def get_embeddings_batch(texts: list[str]) -> list[list[float]]:
    """Generate embeddings for a batch of text chunks efficiently."""
    clean_texts = [t.replace("\n", " ") for t in texts]
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=clean_texts,
    )
    return [item.embedding for item in response.data]
