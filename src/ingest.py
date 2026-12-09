import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from langchain_community.document_loaders import PyPDFLoader
from langchain_community.vectorstores import Chroma
from langchain_text_splitters import RecursiveCharacterTextSplitter

try:
    from .config import CHROMA_COLLECTION_NAME, CHROMA_DB_DIR, RAW_PDF_DIR, ROOT_DIR, SKIP_PDF_SUBSTRINGS
    from .embeddings import get_embedding_model
    from .retrieval_metadata import infer_document_metadata
except ImportError:  # pragma: no cover - script execution support
    from config import CHROMA_COLLECTION_NAME, CHROMA_DB_DIR, RAW_PDF_DIR, ROOT_DIR, SKIP_PDF_SUBSTRINGS
    from embeddings import get_embedding_model
    from retrieval_metadata import infer_document_metadata


def is_knowledge_pdf(path: Path) -> bool:
    name = path.name.lower()
    if not name.endswith(".pdf"):
        return False
    return not any(skip in name for skip in SKIP_PDF_SUBSTRINGS)


def collect_pdfs() -> list[Path]:
    RAW_PDF_DIR.mkdir(parents=True, exist_ok=True)
    pdfs = [p for p in RAW_PDF_DIR.glob("*.pdf") if is_knowledge_pdf(p)]

    if pdfs:
        return sorted(pdfs)

    # Copy Package of Practices PDFs from the project root if the farmer
    # knowledge folder is still empty.
    copied = []
    for path in ROOT_DIR.glob("*.pdf"):
        if not is_knowledge_pdf(path):
            continue
        if not path.name.lower().startswith("pop"):
            continue
        destination = RAW_PDF_DIR / path.name
        if not destination.exists():
            shutil.copy2(path, destination)
        copied.append(destination)
    return sorted(copied)


def ingest_documents() -> int:
    pdfs = collect_pdfs()
    if not pdfs:
        raise FileNotFoundError(
            f"No Package of Practices PDFs found in {RAW_PDF_DIR}. "
            "Copy pop_HF.pdf and pop_veg_culti*.pdf into data/raw_pdfs/"
        )

    print("--- Step 1: Loading Agricultural Manual PDFs ---")
    documents = []
    for pdf_path in pdfs:
        print(f"Loading document: {pdf_path}")
        loader = PyPDFLoader(str(pdf_path))
        documents.extend(loader.load())
    print(f"Total pages successfully loaded: {len(documents)}")

    print("\n--- Step 2: Splitting Documents into Chunks ---")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=500,
        chunk_overlap=80,
        separators=["\n\n", "\n", " ", ""],
    )
    chunks = splitter.split_documents(documents)
    for chunk in chunks:
        chunk.metadata.update(
            infer_document_metadata(
                str(chunk.metadata.get("source", "")),
                chunk.page_content,
            )
        )
    print(f"Total chunks generated: {len(chunks)}")

    print("\n--- Step 3: Generating Embeddings and Building ChromaDB ---")
    Chroma(
        persist_directory=CHROMA_DB_DIR,
        embedding_function=get_embedding_model(),
        collection_name=CHROMA_COLLECTION_NAME,
    ).delete_collection()

    Chroma.from_documents(
        documents=chunks,
        embedding=get_embedding_model(),
        persist_directory=CHROMA_DB_DIR,
        collection_name=CHROMA_COLLECTION_NAME,
    )
    print(f"\n[SUCCESS] Vector indexing complete. Saved to: {CHROMA_DB_DIR}/")
    return len(chunks)


if __name__ == "__main__":
    ingest_documents()
