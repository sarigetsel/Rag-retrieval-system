"""The document library: indexing PDFs and answering questions about them."""
import hashlib
import json
import logging
import re
import shutil
import threading
import time
from pathlib import Path

from . import gemini, pdf, store
from .chunking import split_pages
from .config import settings

log = logging.getLogger("rag")
_status: dict[str, dict] = {}
_lock = threading.Lock()


class DocumentError(ValueError):
    """A problem the user can fix. The message is shown in the interface."""


def _folder(document_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{12}", document_id):
        raise KeyError(document_id)
    return settings.data_dir / document_id


def pdf_path(document_id: str) -> Path:
    path = _folder(document_id) / "document.pdf"
    if not path.exists():
        raise KeyError(document_id)
    return path


def get(document_id: str) -> dict:
    with _lock:
        if document_id in _status:
            return dict(_status[document_id])
    meta = _folder(document_id) / "meta.json"
    if not meta.exists():
        raise KeyError(document_id)
    return json.loads(meta.read_text(encoding="utf-8"))


def list_documents() -> list[dict]:
    found = [json.loads(p.read_text(encoding="utf-8")) for p in settings.data_dir.glob("*/meta.json")]
    with _lock:
        ready = {item["id"] for item in found}
        found += [dict(s) for key, s in _status.items() if key not in ready and s["status"] == "working"]
    return sorted(found, key=lambda item: item["created"], reverse=True)


def add(name: str, content: bytes) -> dict:
    """Save a PDF and index it in the background. The same file is indexed once."""
    if not content.startswith(b"%PDF-"):
        raise DocumentError("הקובץ אינו PDF תקין.")
    document_id = hashlib.sha256(content).hexdigest()[:12]
    folder = _folder(document_id)
    with _lock:
        if _status.get(document_id, {}).get("status") == "working":
            return dict(_status[document_id])
        if (folder / "meta.json").exists():
            _status.pop(document_id, None)
            return json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        _status[document_id] = {
            "id": document_id, "name": name, "status": "working", "stage": "read",
            "created": time.time(), "pages": 0, "chunks": 0, "embedded": 0,
        }
        snapshot = dict(_status[document_id])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "document.pdf").write_bytes(content)
    threading.Thread(target=_index, args=(document_id,), daemon=True).start()
    return snapshot


def _index(document_id: str) -> None:
    def update(**values) -> None:
        with _lock:
            _status[document_id].update(values)

    try:
        try:
            pages = pdf.read_pages(pdf_path(document_id))
        except Exception as exc:
            raise DocumentError("לא הצלחנו לקרוא את הקובץ. ייתכן שהוא פגום או מוגן בסיסמה.") from exc
        update(stage="split", pages=len(pages))
        chunks = split_pages(pages, settings.chunk_size, settings.chunk_overlap)
        if not chunks:
            raise DocumentError("לא נמצא טקסט בקובץ. אם זה מסמך סרוק, צריך להמיר אותו לטקסט קודם.")
        update(stage="embed", chunks=len(chunks))
        vectors = gemini.embed_documents([c.text for c in chunks], lambda done: update(embedded=done))
        update(stage="store")
        store.save(document_id, chunks, vectors)
        try:
            step = max(1, len(chunks) // 12)
            questions = gemini.suggest_questions([c.text for c in chunks[::step]][:12])
        except Exception:  # suggestions are a bonus: indexing still succeeded
            log.exception("Could not suggest questions")
            questions = []
        with _lock:
            meta = _status[document_id] | {"status": "ready", "stage": "done", "questions": questions}
            (_folder(document_id) / "meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            _status[document_id] = meta
    except Exception as exc:
        log.exception("Indexing failed")
        shutil.rmtree(_folder(document_id), ignore_errors=True)
        update(status="failed", error=error_message(exc))


def error_message(exc: Exception) -> str:
    if isinstance(exc, DocumentError):
        return str(exc)
    if isinstance(exc, gemini.QuotaError):
        return "המכסה החינמית של Gemini נגמרה לעכשיו. אפשר לנסות שוב מאוחר יותר."
    return "לא הצלחנו להתחבר לשירות. כדאי לבדוק את החיבור לאינטרנט ואת המפתחות בקובץ ‎.env."


def remove(document_id: str) -> None:
    pdf_path(document_id)
    if get(document_id)["status"] == "working":
        raise DocumentError("אי אפשר למחוק מסמך בזמן העיבוד.")
    store.delete(document_id)
    shutil.rmtree(_folder(document_id), ignore_errors=True)
    with _lock:
        _status.pop(document_id, None)


def find_quote(text: str, quote: str) -> tuple[int, int] | None:
    """Where the quote appears in the text, ignoring differences in spacing."""
    words = quote.strip().strip('"').split()
    if not words:
        return None
    match = re.search(r"\s+".join(map(re.escape, words)), text)
    return match.span() if match else None


def ask(document_id: str, question: str) -> dict:
    """Retrieve the closest chunks, answer from them, and point to the exact evidence."""
    path = pdf_path(document_id)
    matches = store.search(document_id, gemini.embed_query(question), settings.top_k)
    reply = gemini.answer(question, [m["text"] for m in matches]) if matches else {"found": False, "points": []}
    points = [p for p in reply["points"] if p["text"].strip() and 1 <= p["source"] <= len(matches)]
    if not reply["found"] or not points:
        return {"found": False, "points": [], "sources": []}

    pages = {page.number: page for page in pdf.read_pages(path)}
    order = list(dict.fromkeys(p["source"] for p in points))  # numbered by first use
    sources = []
    for number, original in enumerate(order, start=1):
        match = matches[original - 1]
        text, start = match["text"], match["start"]
        positions = pages[match["page"]].positions
        quotes = [find_quote(text, p["quote"]) for p in points if p["source"] == original]
        spans = sorted({span for span in quotes if span})
        marked = [positions[start + i] for a, b in spans for i in range(a, b)]
        sources.append({
            "number": number,
            "page": match["page"],
            "score": round(match["score"], 3),
            "text": text,
            "quotes": spans,
            "boxes": pdf.locate(path, match["page"], list(positions[start : start + len(text)])),
            "quote_boxes": pdf.locate(path, match["page"], marked),
        })
    return {
        "found": True,
        "points": [{"text": p["text"].strip(), "source": order.index(p["source"]) + 1} for p in points],
        "sources": sources,
    }
