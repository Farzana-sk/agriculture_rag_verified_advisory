# Voice-Based Multilingual Agricultural Advisory System

> Ask a farming question by voice or text in **Telugu, Hindi or English**. The answer is released **only if it is verified** against official agricultural documents.

![Python](https://img.shields.io/badge/Python-backend-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)
![React](https://img.shields.io/badge/React-Vite-61dafb)
![ChromaDB](https://img.shields.io/badge/ChromaDB-vector%20store-orange)
![Languages](https://img.shields.io/badge/Languages-Telugu%20%7C%20Hindi%20%7C%20English-green)

Final-year AIML major project, VVIT (AIML-C10). Most agricultural chatbots return an LLM answer with no check on whether it is supported by evidence. This system generates the answer from retrieved Package of Practices (PoP) text and then **verifies it before the farmer sees it**: cosine similarity between the answer and the retrieved evidence, threshold `τ = 0.60`. Answers that fail verification are refused instead of shown.

## Features

- Voice or text questions in Telugu, Hindi and English (Groq Whisper speech-to-text)
- Multilingual dense retrieval from official PoP PDFs (ChromaDB + BGE-M3)
- Hybrid retrieval (BM25 + dense search), reciprocal-rank fusion, and BGE reranking
- Crop and Andhra-region metadata filters, with source/page citations
- Answer generation restricted to the retrieved context (Groq `openai/gpt-oss-20b`)
- **Answer verification with a visible Trust Score** (PASS / REJECT at `τ = 0.60`)
- Source citations (file and page) for every answer
- Safe Telugu/Hindi translation: numbers and units are checked after translation, and a failed translation is never shown as a confirmed answer
- Spoken answers (edge-tts neural voices), played in short pieces so playback starts quickly
- History of previous questions

## Pipeline

![Architecture](docs/screenshots/architecture_diagram.png)

1. Speech-to-text (Groq Whisper) and language detection
2. Hybrid retrieval over ChromaDB: BGE-M3 (`BAAI/bge-m3`) multilingual dense embeddings plus BM25 keyword search, merged with Reciprocal Rank Fusion, optional reranking with `BAAI/bge-reranker-base`, and crop/region metadata filters
3. Groq LLM generation (`openai/gpt-oss-20b`; context-only)
4. Cosine similarity verification (`tau = 0.6`). The verifier keeps using `sentence-transformers/all-MiniLM-L6-v2` so trust scores stay comparable across retriever changes
5. Text-to-speech of the verified (or refused) answer

Retrieval searches both the English rewrite and the original Telugu/Hindi query. Verification is always done on the **English** answer against the English source text. Translation happens only after an answer has passed.

## Screenshots

| English verified answer | Telugu verified answer |
| --- | --- |
| ![English answer](docs/screenshots/English%20output1.png) | ![Telugu answer](docs/screenshots/Telugu%20output.png) |

| English, second example | Hindi answer |
| --- | --- |
| ![English answer 2](docs/screenshots/English%20output2.png) | ![Hindi answer](docs/screenshots/Hindi%20Output.png) |

| English refused (not in documents) | Telugu refused |
| --- | --- |
| ![English refused](docs/screenshots/English%20Reject.png) | ![Telugu refused](docs/screenshots/Telugu%20Reject.png) |

## Evaluation

`python src/evaluate_verifier.py` runs the full pipeline on a labelled question set and compares **plain RAG (every answer released)** with **RAG + verification**. Questions are labelled PASS (answer is in the documents), REJECT (not in the documents) or BOUNDARY (partly covered; not counted in accuracy).

The published figures below are the existing MiniLM-only retrieval baseline. Re-run both evaluators after rebuilding the BGE-M3 index to measure the current retrieval setup.

| | English (30 questions) | Telugu (20 questions) |
| --- | --- | --- |
| Plain RAG: unsafe answers released (question not in documents) | 10 / 10 (100%) | 5 / 5 (100%) |
| RAG + verification: unsafe answers released | 4 / 10 (40%) | 2 / 5 (40%) |
| RAG + verification: valid answers refused (false rejects) | 5 / 15 (33.3%) | 5 / 13 (38.5%) |
| Accuracy on PASS/REJECT rows | 64.0% | 61.1% |
| ROC-AUC of the cosine score | 0.713 | 0.646 |
| Mean score, answerable / unanswerable | 0.637 / 0.596 | 0.664 / 0.498 |

Verification cuts unsafe releases from 100% to 40% (English) and 40% (Telugu), at the cost of refusing some valid answers. The threshold sweep in the output shows this trade-off: a lower `τ` refuses fewer valid answers but lets more unsafe ones through. The question sets are small, so these numbers are indicative, not definitive. Scores vary slightly between runs because the answers are regenerated, so treat these numbers as indicative.

## Quick start

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Put your Groq key in `.env`, then build the knowledge base and start the backend:

```bash
python src/ingest.py
python run_api.py
```

The first ingest downloads the BGE-M3 model (about 2 GB) and takes roughly 15 to 30 minutes on CPU.

Ingestion rebuilds the active model-specific Chroma collection with crop/region metadata while preserving other collections. Re-run it whenever you change `EMBEDDING_MODEL_NAME` or update the source PDFs. The existing MiniLM verifier model remains separate so the `τ = 0.60` verification behavior stays calibrated.

In another terminal, start the UI:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173

Run the evaluations:

```bash
python src/evaluate_verifier.py
python src/evaluate_verifier.py data/test_questions_telugu.csv
python src/evaluate_retrieval.py
python src/evaluate_retrieval.py data/test_questions_telugu.csv
```

The retrieval evaluator reports source-hit Recall@1/3/5 and MRR against the cited `source` labels in the gold question sets. It writes per-question results under `data/retrieval_evaluation_results_*.csv`.

### Retrieval evaluation (M2)

```bash
python src/retrieval_eval.py --live --telugu --tag bgem3_hybrid
```

BGE-M3 index (2018 chunks); gold set English n=13, Telugu n=9.

| Setup | Lang | Recall@1 | Recall@5 | Recall@10 | MRR |
|---|---|---|---|---|---|
| BGE-M3 hybrid | en | 0.38 | 0.46 | 0.46 | 0.41 |
| BGE-M3 hybrid | te | 0.22 | 0.33 | 0.33 | 0.24 |
| BGE-M3 hybrid + rerank | en | 0.38 | 0.46 | 0.46 | 0.42 |
| BGE-M3 hybrid + rerank | te | 0.33 | 0.33 | 0.33 | 0.33 |

The gold set is small, so one question changes a score by 8 to 11 points; the full table is in `docs/m2/live_comparison.md`.

## Project layout

```text
src/                 FastAPI backend: RAG, verification, translation, STT, TTS
  pipeline.py        retrieve -> generate -> verify -> translate
  retrieve.py        BM25 + dense retrieval -> reciprocal-rank fusion -> reranking
  retrieval_metadata.py  crop/region labels and query filters
  evaluate_retrieval.py  source-hit Recall@k and MRR
  verify.py          cosine-similarity verification (tau = 0.60)
  language.py        language detection, safe translation, speech text
  evaluate_verifier.py   with vs without verification
frontend/            React UI: trust score, sources, voice playback
data/raw_pdfs/       knowledge-base PDFs (official PoP documents)
data/test_questions.csv, test_questions_telugu.csv   evaluation sets
docs/screenshots/    images used in this README
```

## Tests

```bash
python -m unittest src.test_language_speech
```

Run retrieval-engine tests with:

```bash
python -m unittest src.test_retrieval_engine
```

## Limitations

- Cosine similarity measures how close the answer is to the evidence, not whether every fact in it is correct. A fluent but wrong answer can still score high, so the Trust Score supports, and does not replace, expert advice.
- The knowledge base covers only the PDFs in `data/raw_pdfs/`; other questions are refused.
- Telugu and Hindi retrieval also searches the original question, but a poor English rewrite can still affect generation and reranking.
- BGE-M3 and the BGE reranker are local Hugging Face models; first use requires downloading them. Rebuild the vector index after changing the embedding model.
- Hindi has basic support and limited testing; Telugu and English are the primary languages.
- The prototype stores query history in SQLite. PostgreSQL is the planned production database.
- Advice is decision support for farmers, not a replacement for the local agriculture officer.

## Future work

- Claim-level verification (check each statement of the answer separately)
- Multilingual embeddings so Telugu and Hindi text can be retrieved directly
- Larger evaluation sets and wider Hindi testing
- PostgreSQL for production, and a trusted-source web fallback for questions outside the documents
#we have worked on this

## Team

Vasireddy Venkatadri Institute of Technology (VVIT), AIML-C10  
Guide: Mr. Merigala Kishore Babu

| Roll | Name |
| --- | --- |
| 24BQ5A6114 | Shaik Farzana |
| 24BQ5A6116 | Thummalagunta Sumanth |
| 23BQ1A61F6 | Pratikantam Veda Priyanka |
| 23BQ1A61B6 | Ravela Rupesh |
