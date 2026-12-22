"""Offline tests: no API keys and no network needed."""
import pytest

from rag import gemini, library, pdf, store
from rag.chunking import split_pages
from rag.config import settings


def cleaned(raw: str) -> str:
    text, positions = pdf.clean_page_text(raw)
    assert len(text) == len(positions)
    return text


def test_english_terms_inside_hebrew_are_put_back_in_order():
    assert cleaned("אלגוריתם Robin Round מחלק זמן") == "אלגוריתם Round Robin מחלק זמן"


def test_misplaced_punctuation_is_repaired():
    assert cleaned("תהליך א דורש ,6 תהליך ב דורש 3") == "תהליך א דורש 6, תהליך ב דורש 3"
    assert cleaned("בין 10 ל100- אלפיות") == "בין 10 ל-100 אלפיות"
    assert cleaned(".4 תזמון תהליכים") == "4. תזמון תהליכים"
    assert cleaned("Round Robin .5\r\nפרק על תזמון").startswith("5. Round Robin")


def test_english_pages_are_left_alone():
    assert cleaned("Robin Round ,6 and .5") == "Robin Round ,6 and .5"


def test_empty_page():
    assert pdf.clean_page_text(" \r\n ") == ("", ())


def test_sample_chunks_map_back_to_their_page():
    pages = pdf.read_pages(settings.sample_pdf)
    chunks = split_pages(pages, 300, 60)
    assert len(pages) == 13 and {c.page for c in chunks} == set(range(1, 14))
    for chunk in chunks:
        assert len(chunk.text) <= 300
        assert pages[chunk.page - 1].text[chunk.start :].startswith(chunk.text)


def test_highlight_is_one_box_per_line_inside_the_page():
    page = pdf.read_pages(settings.sample_pdf)[5]
    start = page.text.index("אלגוריתם Round Robin")
    end = page.text.index("לסוף התור.") + len("לסוף התור.")
    boxes = pdf.locate(settings.sample_pdf, 6, list(page.positions[start:end]))
    assert len(boxes) == 2
    assert all(0 <= b["x"] and b["x"] + b["w"] <= 100 and 0 <= b["y"] <= 100 for b in boxes)


def test_find_quote_ignores_spacing_and_rejects_invented_text():
    assert library.find_quote("א ב\nג ד", "ב ג") == (2, 5)
    assert library.find_quote("א ב", "משפט שלא קיים") is None
    assert library.find_quote("א ב", "") is None


def test_bad_uploads_and_ids_are_rejected():
    with pytest.raises(library.DocumentError):
        library.add("x.pdf", b"not a pdf")
    for bad in ("../../etc", "zz", ""):
        with pytest.raises(KeyError):
            library.get(bad)


@pytest.fixture
def document(tmp_path, monkeypatch):
    page = pdf.read_pages(settings.sample_pdf)[5]
    matches = [{"score": 0.8, "page": 6, "start": 0, "text": page.text[:200]},
               {"score": 0.7, "page": 6, "start": 200, "text": page.text[200:400]}]
    monkeypatch.setattr(library, "pdf_path", lambda _: settings.sample_pdf)
    monkeypatch.setattr(gemini, "embed_query", lambda _: [0.0])
    monkeypatch.setattr(store, "search", lambda *_: matches)
    return matches


def test_answer_sources_are_numbered_by_first_use(document, monkeypatch):
    quote = document[1]["text"][20:60]
    monkeypatch.setattr(gemini, "answer", lambda *_: {"found": True, "points": [
        {"text": "ראשון", "source": 2, "quote": quote},
        {"text": "שני", "source": 1, "quote": "ציטוט מומצא"},
        {"text": "מקור שאינו קיים", "source": 9, "quote": ""},
    ]})
    result = library.ask("x", "שאלה")
    assert [p["source"] for p in result["points"]] == [1, 2]
    assert result["sources"][0]["quotes"] and result["sources"][0]["quote_boxes"]
    assert result["sources"][1]["quotes"] == [] and result["sources"][1]["quote_boxes"] == []


def test_no_answer(document, monkeypatch):
    monkeypatch.setattr(gemini, "answer", lambda *_: {"found": False, "points": []})
    assert library.ask("x", "שאלה") == {"found": False, "points": [], "sources": []}
