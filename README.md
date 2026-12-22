# Ask the Document

Upload a PDF, ask a question in plain language, and get an answer in which every sentence links to the exact place it came from. If the document does not contain the answer, the app says so.

Built for Hebrew documents, and answers in the language of the question.

[![The app indexing a PDF and answering questions, with the evidence highlighted on the page](docs/demo.gif)](docs/demo.mp4)

[Watch the full video with music](

https://github.com/user-attachments/assets/b84aae7d-460c-4737-9821-9348e662c1a7

)

![An answer with its sources](docs/screenshot.png)

## How it works

![Architecture](docs/architecture-en.png)

1. **Read.** Text is extracted per page with PDFium. Hebrew PDFs often come out with English terms and punctuation reversed, and `rag/pdf.py` repairs that.
2. **Split.** Pages are cut into overlapping chunks of about 500 characters. Each chunk remembers its page and position.
3. **Embed and store.** Gemini turns each chunk into a 768-dimension vector, stored in Pinecone. Each document has its own namespace.
4. **Retrieve.** The question is embedded too, and Pinecone returns the five closest chunks.
5. **Answer.** Gemini sees only those chunks and must return a source and a word-for-word quote for every point. The server checks that the quote really appears in the source before highlighting it.

## Run it

Requires Python 3.12+ and two keys, both available on a free tier: [Google AI Studio](https://aistudio.google.com/apikey) and [Pinecone](https://app.pinecone.io).

```bash
python -m venv .venv
.venv\Scripts\activate        # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # then fill in the two keys
python app.py
```

Open http://127.0.0.1:8000 and choose the sample document or upload your own PDF.

## Retrieval quality

`python evaluate.py` asks 12 questions about the sample booklet, worded differently from the text, and checks whether the right page is found.

| chunk_size | chunk_overlap | chunks | Hit@1 | Hit@3 | MRR |
|---|---|---|---|---|---|
| 250 | 40 | 50 | 10/12 | 12/12 | 0.92 |
| **500** | **80** | **25** | **11/12** | **12/12** | **0.96** |
| 1000 | 150 | 13 | 9/12 | 12/12 | 0.88 |

This is a small test on a short document. It guided the choice of 500 characters, and is not a general benchmark.

## Project layout

| Path | What it does |
|---|---|
| `app.py` | FastAPI server and JSON API |
| `rag/pdf.py` | Text extraction, Hebrew repair, page images, highlight positions |
| `rag/chunking.py` | Splitting pages into chunks |
| `rag/gemini.py` | Embeddings and grounded answers |
| `rag/store.py` | Pinecone |
| `rag/library.py` | Indexing documents and answering questions |
| `web/` | Interface in plain HTML, CSS and JavaScript |
| `intro_to_rag.ipynb` | The pipeline explained step by step |
| `evaluate.py` | Retrieval evaluation |
| `tests/` | Tests that need no keys and no network: `python -m pytest` |

## Limits

- Scanned PDFs need OCR first, because there is no text to extract.
- The free tiers limit requests per minute and per day. A long book can take several minutes to index.
- The server is meant for local use and has no user accounts.
