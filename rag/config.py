"""Settings, read once from the environment or from .env."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _list(name: str, default: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in os.getenv(name, default).split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    google_api_key: str = os.getenv("GOOGLE_API_KEY", "")
    pinecone_api_key: str = os.getenv("PINECONE_API_KEY", "")
    index_name: str = os.getenv("PINECONE_INDEX_NAME", "rag-llm-index")
    cloud: str = os.getenv("PINECONE_CLOUD", "aws")
    region: str = os.getenv("PINECONE_REGION", "us-east-1")
    # Tried in order: if one model is out of free quota, the next one answers.
    chat_models: tuple[str, ...] = _list(
        "GOOGLE_CHAT_MODELS", "gemini-2.5-flash,gemini-3.5-flash-lite,gemini-flash-lite-latest"
    )
    embedding_model: str = os.getenv("GOOGLE_EMBEDDING_MODEL", "gemini-embedding-001")
    embedding_dimension: int = int(os.getenv("EMBEDDING_DIMENSION", "768"))
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "500"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "80"))
    top_k: int = int(os.getenv("TOP_K", "5"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "25"))
    data_dir: Path = ROOT / "data"
    sample_pdf: Path = ROOT / "samples" / "operating_systems.pdf"

    def missing_keys(self) -> list[str]:
        pairs = {"GOOGLE_API_KEY": self.google_api_key, "PINECONE_API_KEY": self.pinecone_api_key}
        return [name for name, value in pairs.items() if not value]


settings = Settings()
