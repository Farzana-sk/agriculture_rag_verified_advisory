"""Shared helpers for the M1 / M2 scripts: chunk loading, gold Q&A loading, answer-hit test."""
import re
from pathlib import Path

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_PDF_DIR = ROOT_DIR / "data" / "raw_pdfs"
DATA_DIR = ROOT_DIR / "data"

SKIP_PDF_SUBSTRINGS = (
    "test_questions", "project_abstract", "reference", "context-aware", "collini", "panchangam",
)
STOPWORDS = {"a", "an", "the", "of", "in", "on", "and", "or", "to", "for", "with", "is",
             "are", "at", "by", "from", "as", "it", "its", "be"}


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower().replace(",", ""))


def _stem(token: str) -> str:
    return token[:-1] if len(token) > 3 and token.endswith("s") else token


def answer_hit(chunk_text: str, answer: str) -> bool:
    """True if the chunk contains the expected answer: every number of the answer must be
    present and at least 80% of its words (plural-insensitive)."""
    need = [t for t in tokens(answer) if t not in STOPWORDS]
    if not need:
        return False
    have = {_stem(t) for t in tokens(chunk_text)}
    numbers = [t for t in need if t.isdigit()]
    words = [_stem(t) for t in need if not t.isdigit()]
    if any(n not in have for n in numbers):
        return False
    if words:
        return sum(w in have for w in words) / len(words) >= 0.8
    return True


def label_to_files(label: str, filenames: list[str]) -> list[str]:
    """Map a gold 'source' label such as 'Cotton.pdf p1' or 'pop_veg_culti' to PDF names."""
    label = (label or "").lower().strip()
    if label in {"", "none", "nan"}:
        return []
    stem = re.split(r"\s+p\d", label)[0].replace(".pdf", "").strip()
    return [f for f in filenames if stem and stem in f.lower()]


def is_knowledge_pdf(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith(".pdf") and not any(s in name for s in SKIP_PDF_SUBSTRINGS)


def load_chunks(raw_dir: Path = RAW_PDF_DIR):
    """Chunk the PDFs exactly like src/ingest.py (500 chars, overlap 80, per page).
    Returns (chunks, page_stats). chunk = {file, page, text}."""
    from pypdf import PdfReader
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=500, chunk_overlap=80, separators=["\n\n", "\n", " ", ""])
    chunks, page_stats = [], []
    for pdf in sorted(p for p in raw_dir.glob("*.pdf") if is_knowledge_pdf(p)):
        reader = PdfReader(str(pdf))
        for index, page in enumerate(reader.pages):
            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""
            page_stats.append({"file": pdf.name, "page": index + 1, "chars": len(text.strip())})
            for piece in splitter.split_text(text):
                chunks.append({"file": pdf.name, "page": index + 1, "text": piece})
    return chunks, page_stats


def is_boilerplate(text: str) -> bool:
    """Same cover-page filter as src/retrieve.py."""
    lowered = text.lower()
    if len(text.strip()) < 80:
        return True
    markers = ("published by", "prepared by", "training manual",
               "central agricultural research institute",
               "central island agricultural research institute")
    if sum(m in lowered for m in markers) >= 2:
        return True
    return "package of practices" in lowered and len(text) < 350


def load_gold():
    """Answerable gold questions (expected_verdict == PASS) from both CSVs."""
    rows = []
    en = pd.read_csv(DATA_DIR / "test_questions.csv")
    for r in en[en["expected_verdict"] == "PASS"].itertuples():
        rows.append({"id": r.id, "lang": "en", "question": r.question,
                     "answer": str(r.expected_answer), "source": str(r.source)})
    te_path = DATA_DIR / "test_questions_telugu.csv"
    if te_path.exists():
        te = pd.read_csv(te_path)
        for r in te[te["expected_verdict"] == "PASS"].itertuples():
            rows.append({"id": r.id, "lang": "te", "question": r.question,
                         "answer": str(r.expected_answer_en), "source": str(r.source)})
    return rows