"""Retrieval quality for several chunk sizes, on the sample document.

For each question we know the page that holds the answer. We check whether a chunk
from that page is ranked first (Hit@1), is in the top three (Hit@3), and the mean
reciprocal rank (MRR). Run with: python evaluate.py
"""
import numpy as np

from rag import gemini, pdf
from rag.chunking import split_pages
from rag.config import settings

QUESTIONS = [
    ("למה תוכנית רגילה לא יכולה לבצע כל פקודה במעבד?", 2),
    ("איפה נשמרים ערכי האוגרים כשתהליך מפסיק לרוץ?", 3),
    ("למה שרתים מעדיפים לא ליצור תהליך חדש לכל בקשה?", 4),
    ("איך מונעים מתהליך חלש לחכות לנצח?", 5),
    ("מה קורה כשפרוסת הזמן קצרה מדי?", 6),
    ("איך מאפשרים לחמישה תהליכונים להשתמש במשאב יחד?", 7),
    ("אילו תנאים חייבים להתקיים כדי ששני תהליכים ייתקעו?", 8),
    ("מה עושה המערכת כשהמידע המבוקש לא נמצא ב-RAM?", 9),
    ("מתי תוספת זיכרון דווקא מזיקה?", 10),
    ("איפה שמור השם של הקובץ ב-Unix?", 11),
    ("איך מעבירים בלוק גדול לזיכרון בלי להעסיק את המעבד?", 12),
    ("איך מקשים על תוקף לדעת לאן לקפוץ בזיכרון?", 13),
]
CONFIGURATIONS = [(250, 40), (500, 80), (1000, 150)]


def main() -> None:
    pages = pdf.read_pages(settings.sample_pdf)
    queries = np.array([gemini.embed_query(question) for question, _ in QUESTIONS])
    expected = [page for _, page in QUESTIONS]
    print("| chunk_size | chunk_overlap | chunks | Hit@1 | Hit@3 | MRR |")
    print("|---|---|---|---|---|---|")
    for size, overlap in CONFIGURATIONS:
        chunks = split_pages(pages, size, overlap)
        vectors = np.array(gemini.embed_documents([c.text for c in chunks]))
        ranks = []
        for scores, page in zip(queries @ vectors.T, expected, strict=True):
            ranked = [chunks[i].page for i in np.argsort(-scores)]
            ranks.append(ranked.index(page) + 1)
        hit = lambda k: sum(rank <= k for rank in ranks)  # noqa: E731
        total = len(ranks)
        mrr = sum(1 / rank for rank in ranks) / total
        print(f"| {size} | {overlap} | {len(chunks)} | {hit(1)}/{total} | {hit(3)}/{total} | {mrr:.2f} |")


if __name__ == "__main__":
    main()
