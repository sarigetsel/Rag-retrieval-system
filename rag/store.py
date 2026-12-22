"""Pinecone vector store. Each document lives in its own namespace."""
import time

import truststore
from pinecone import Pinecone, ServerlessSpec
from pinecone.errors.exceptions import NotFoundError

from .chunking import Chunk
from .config import settings
from .once import once

truststore.inject_into_ssl()


@once
def index():
    pc = Pinecone(api_key=settings.pinecone_api_key)
    name = f"{settings.index_name}-{settings.embedding_dimension}"
    if name not in [item["name"] for item in pc.list_indexes()]:
        pc.create_index(
            name=name,
            dimension=settings.embedding_dimension,
            metric="dotproduct",
            spec=ServerlessSpec(cloud=settings.cloud, region=settings.region),
        )
        while not pc.describe_index(name).status["ready"]:
            time.sleep(1)
    return pc.Index(name)


def save(namespace: str, chunks: list[Chunk], vectors: list[list[float]], batch_size: int = 100) -> None:
    items = [
        {
            "id": f"chunk-{chunk.id}",
            "values": vector,
            "metadata": {"page": chunk.page, "start": chunk.start, "text": chunk.text},
        }
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
    for start in range(0, len(items), batch_size):
        index().upsert(vectors=items[start : start + batch_size], namespace=namespace)
    # New vectors take a moment to become searchable.
    for _ in range(40):
        stats = index().describe_index_stats()
        found = stats["namespaces"].get(namespace)
        if found and found["vector_count"] >= len(items):
            return
        time.sleep(1)


def search(namespace: str, vector: list[float], top_k: int) -> list[dict]:
    result = index().query(vector=vector, top_k=top_k, namespace=namespace, include_metadata=True)
    return [
        {
            "score": float(match["score"]),
            "page": int(match["metadata"]["page"]),
            "start": int(match["metadata"]["start"]),
            "text": match["metadata"]["text"],
        }
        for match in result["matches"]
    ]


def delete(namespace: str) -> None:
    try:
        index().delete(delete_all=True, namespace=namespace)
    except NotFoundError:
        pass  # already gone
