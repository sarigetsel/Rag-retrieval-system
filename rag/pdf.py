"""PDF reading: clean text per page, page images, and highlight boxes.

Every cleaned character keeps its index in the original page, so a chunk of text
can always be traced back to its exact place on the printed page.
"""
import io
import re
import threading
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium

_HEBREW = re.compile(r"[\u0590-\u05ff]")
_LATIN_RUN = re.compile(r"[A-Za-z][\w.+-]*(?: [A-Za-z][\w.+-]*)+")
_LEADING_MARK = re.compile(r"(?:(?<= )|^)[,.](\d+)(?= |$)")
_TRAILING_HYPHEN = re.compile(r"(?<=[\u0590-\u05ff])\d+-(?= |$)")
_TRAILING_NUMBER = re.compile(r"(.*\S) (\.\d+) *")
_LOCK = threading.Lock()  # PDFium is not thread-safe


@dataclass(frozen=True)
class Page:
    number: int
    text: str
    positions: tuple[int, ...]  # original PDF index of each character in text


def _fix_rtl_line(chars: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Undo extraction errors on Hebrew pages: 'Robin Round', ',6', '100-' and 'Title .5'."""
    text = "".join(c for c, _ in chars)
    if not _HEBREW.search(text):
        heading = _TRAILING_NUMBER.fullmatch(text)
        if heading:
            title, number = heading.end(1), heading.start(2)
            digits = chars[number + 1 : heading.end(2)]
            return digits + [chars[number], chars[title]] + chars[:title]
        return chars
    for match in _LATIN_RUN.finditer(text):
        start, end = match.span()
        words, word = [], []
        for item in chars[start:end]:
            if item[0] == " ":
                words.append(word)
                word = []
            else:
                word.append(item)
        words.append(word)
        spaces = [item for item in chars[start:end] if item[0] == " "]
        fixed: list[tuple[str, int]] = []
        for i, w in enumerate(reversed(words)):
            if i:
                fixed.append(spaces[i - 1])
            fixed.extend(w)
        chars[start:end] = fixed
    for match in _LEADING_MARK.finditer(text):
        start, end = match.span()
        chars[start:end] = chars[start + 1 : end] + [chars[start]]
    for match in _TRAILING_HYPHEN.finditer(text):
        start, end = match.span()
        chars[start:end] = [chars[end - 1]] + chars[start : end - 1]
    return chars


def clean_page_text(raw: str) -> tuple[str, tuple[int, ...]]:
    """Rejoin wrapped lines into paragraphs and collapse repeated spaces."""
    lines: list[list[tuple[str, int]]] = [[]]
    for index, char in enumerate(raw):
        if char == "\n":
            lines.append([])
        elif char == "\r" or char == "\ufffe":
            continue
        else:
            lines[-1].append((" " if char.isspace() else char, index))
    lines = [line for line in lines if any(c != " " for c, _ in line)]
    if not lines:
        return "", ()

    full_width = max(len(line) for line in lines)
    is_rtl = bool(_HEBREW.search(raw))
    out: list[tuple[str, int]] = []
    for n, line in enumerate(lines):
        if n:
            previous = "".join(c for c, _ in lines[n - 1]).rstrip()
            wrapped = len(previous) > full_width * 0.72 and previous[-1] not in ".:?!"
            out.append((" " if wrapped else "\n", line[0][1]))
        out.extend(_fix_rtl_line(line) if is_rtl else line)

    result: list[tuple[str, int]] = []
    for char, index in out:
        if char == " " and (not result or result[-1][0] in " \n"):
            continue
        result.append((char, index))
    return "".join(c for c, _ in result), tuple(i for _, i in result)


def read_pages(path: Path) -> list[Page]:
    with _LOCK:
        document = pdfium.PdfDocument(path)
        try:
            raw = [page.get_textpage().get_text_range() for page in document]
        finally:
            document.close()
    return [Page(i, *clean_page_text(text)) for i, text in enumerate(raw, start=1)]


def render_page(path: Path, number: int, scale: float = 2.0) -> bytes:
    with _LOCK:
        document = pdfium.PdfDocument(path)
        try:
            image = document[number - 1].render(scale=scale).to_pil()
        finally:
            document.close()
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def locate(path: Path, number: int, positions: list[int]) -> list[dict[str, float]]:
    """One box per printed line, in percent of the page size."""
    with _LOCK:
        document = pdfium.PdfDocument(path)
        try:
            page = document[number - 1]
            width, height = page.get_size()
            text_page = page.get_textpage()
            boxes = [text_page.get_charbox(i, loose=True) for i in sorted(set(positions))]
        finally:
            document.close()

    lines: list[list[float]] = []
    for left, bottom, right, top in boxes:
        if right - left <= 0 or top - bottom <= 0:
            continue
        middle = (top + bottom) / 2
        for line in lines:
            if line[1] < middle < line[3]:
                line[0], line[2] = min(line[0], left), max(line[2], right)
                line[1], line[3] = min(line[1], bottom), max(line[3], top)
                break
        else:
            lines.append([left, bottom, right, top])
    return [
        {
            "x": round(100 * left / width, 3),
            "y": round(100 * (height - top) / height, 3),
            "w": round(100 * (right - left) / width, 3),
            "h": round(100 * (top - bottom) / height, 3),
        }
        for left, bottom, right, top in lines
    ]
