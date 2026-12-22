"""Splitting pages into overlapping chunks that remember where they came from."""
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from .pdf import Page


@dataclass(frozen=True)
class Chunk:
    id: int
    page: int
    start: int  # offset inside the cleaned page text
    text: str


def split_pages(pages: list[Page], chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    """Chunks never cross a page, so every citation has one exact page number."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n", ". ", " ", ""],
        keep_separator="end",
        add_start_index=True,
    )
    chunks: list[Chunk] = []
    for page in pages:
        for part in splitter.create_documents([page.text]):
            chunks.append(Chunk(len(chunks), page.number, part.metadata["start_index"], part.page_content))
    return chunks
