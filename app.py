"""Web server: serves the interface and the JSON API. Run with: python app.py"""
import logging

import uvicorn
from fastapi import FastAPI, HTTPException, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from rag import library, pdf
from rag.config import ROOT, settings

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Document Q&A")


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=500)


@app.exception_handler(KeyError)
def not_found(_, __):
    return JSONResponse({"detail": "המסמך לא נמצא."}, status_code=404)


@app.exception_handler(library.DocumentError)
def bad_document(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.get("/api/documents")
def documents():
    return {"documents": library.list_documents(), "missing_keys": settings.missing_keys()}


@app.post("/api/documents", status_code=202)
def upload(file: UploadFile):
    limit = settings.max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise library.DocumentError(f"הקובץ גדול מ-{settings.max_upload_mb} מגה.")
    return library.add(file.filename or "document.pdf", content)


@app.post("/api/documents/sample", status_code=202)
def sample():
    return library.add("מבוא למערכות הפעלה.pdf", settings.sample_pdf.read_bytes())


@app.get("/api/documents/{document_id}")
def document(document_id: str):
    return library.get(document_id)


@app.delete("/api/documents/{document_id}", status_code=204)
def delete(document_id: str):
    library.remove(document_id)


@app.get("/api/documents/{document_id}/pages/{number}.png")
def page_image(document_id: str, number: int):
    path = library.pdf_path(document_id)
    if not 1 <= number <= library.get(document_id)["pages"]:
        raise HTTPException(404)
    return Response(pdf.render_page(path, number), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=86400"})


@app.post("/api/documents/{document_id}/ask")
def ask(document_id: str, body: Question):
    library.pdf_path(document_id)
    try:
        return library.ask(document_id, body.question.strip())
    except Exception as exc:
        logging.exception("Question failed")
        raise HTTPException(503, library.error_message(exc)) from exc


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
