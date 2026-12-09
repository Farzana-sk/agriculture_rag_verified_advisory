"""M2: retrieval evaluation with Recall@k and MRR.

Compares on the gold Q&A set (answerable questions only):
  dense               MiniLM embeddings, cosine (what the system uses)
  dense + crop filter dense, restricted to the crop's own PDF (src/retrieve.py logic)
  BM25                keyword retrieval
  hybrid (RRF)        dense + BM25 fused with Reciprocal Rank Fusion
  hybrid + crop       hybrid, restricted to the crop's own PDF
  dense multilingual  (--multilingual) paraphrase-multilingual-MiniLM on the RAW question

A retrieved chunk counts as a hit when it contains the expected answer (see
gold_utils.answer_hit). Rank = position of the first hit among the top 10.
  Recall@k = share of questions with a hit in the top k;  MRR = mean of 1/rank (0 if none).

LIVE MODE (--live --tag NAME) evaluates the real retriever in src/retrieve.py with whatever
settings are active (EMBEDDING_MODEL_NAME, RERANK_ENABLED ...) and appends one row per run to
docs/m2/live_runs.csv, then rebuilds docs/m2/live_comparison.md. Use it to compare setups, e.g.
  $env:EMBEDDING_MODEL_NAME="sentence-transformers/all-MiniLM-L6-v2"; $env:RERANK_ENABLED="false"
  python src/ingest.py ; python src/retrieval_eval.py --live --tag minilm_hybrid

Run from the project root:
  python src/retrieval_eval.py                       English questions
  python src/retrieval_eval.py --telugu              + Telugu questions (needs GROQ_API_KEY for the rewrite)
  python src/retrieval_eval.py --telugu --multilingual
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gold_utils import (DATA_DIR, ROOT_DIR, answer_hit, is_boilerplate, label_to_files,
                        load_chunks, load_gold, tokens)

OUT = ROOT_DIR / "docs" / "m2"
TOP = 10          # ranks evaluated
CANDIDATES = 50   # candidate list size before filtering / fusion
RRF_K = 60
BASE_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
MULTI_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class Embedder:
    """Sentence-transformers wrapper with an on-disk cache for the chunk embeddings."""

    def __init__(self, name: str):
        from sentence_transformers import SentenceTransformer
        self.name = name
        self.model = SentenceTransformer(name)

    def docs(self, texts):
        slug = self.name.split("/")[-1]
        cache = DATA_DIR / f".emb_cache_{slug}_{len(texts)}.npy"
        if cache.exists():
            return np.load(cache)
        vectors = self.model.encode(texts, normalize_embeddings=True, batch_size=64,
                                    show_progress_bar=True)
        np.save(cache, vectors)
        return vectors

    def queries(self, texts):
        return self.model.encode(texts, normalize_embeddings=True)


class TfidfStub:
    """Offline stand-in used only to test this script without model downloads."""

    def __init__(self, texts):
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.vec = TfidfVectorizer(lowercase=True).fit(texts)

    def docs(self, texts):
        return self.vec.transform(texts).toarray().astype("float32")

    def queries(self, texts):
        return self.vec.transform(texts).toarray().astype("float32")


def preferred_files(query: str) -> set[str]:
    from retrieve import _preferred_files  # same crop logic as the live system
    return _preferred_files(query)


def crop_filter(order, files, query):
    preferred = preferred_files(query)
    if not preferred:
        return order
    filtered = [i for i in order if files[i].lower() in preferred]
    return filtered if len(filtered) >= 3 else order


def rrf(*orders):
    scores = defaultdict(float)
    for order in orders:
        for rank, idx in enumerate(order, start=1):
            scores[idx] += 1.0 / (RRF_K + rank)
    return sorted(scores, key=scores.get, reverse=True)


def english_query(question: str, cache: dict) -> str:
    if question in cache:
        return cache[question]
    from language import rewrite_to_english
    cache[question] = rewrite_to_english(question)
    return cache[question]


def run_live(args, gold, texts) -> None:
    """Evaluate src/retrieve.py::retrieve_documents exactly as the app calls it."""
    from retrieve import retrieve_documents

    rows = []
    for g in gold:
        extra = [g["question"]] if g["lang"] != "en" else None
        try:
            found = retrieve_documents(g["query"], k=TOP, additional_queries=extra)
        except TypeError:  # older retrieve.py without additional_queries
            found = retrieve_documents(g["query"], k=TOP)
        rank = next((r for r, s in enumerate(found, 1) if answer_hit(s["snippet"], g["answer"])), None)
        rows.append({"id": g["id"], "lang": g["lang"], "in_kb": g["in_kb"], "rank": rank})
        print(f"{g['id']}: first hit at rank {rank or '-'}")

    runs_path = OUT / "live_runs.csv"
    fields = ["tag", "lang", "n", "R@1", "R@3", "R@5", "R@10", "MRR"]
    old = []
    if runs_path.exists():
        with open(runs_path, encoding="utf-8-sig") as fh:
            old = [r for r in csv.DictReader(fh) if r["tag"] != args.tag]
    new = []
    for lang in sorted({r["lang"] for r in rows}):
        sub = [r for r in rows if r["lang"] == lang and r["in_kb"]]
        if not sub:
            continue
        n = len(sub)
        entry = {"tag": args.tag, "lang": lang, "n": n}
        for k in (1, 3, 5, 10):
            entry[f"R@{k}"] = f"{sum(1 for r in sub if r['rank'] and r['rank'] <= k) / n:.2f}"
        entry["MRR"] = f"{sum(1 / r['rank'] for r in sub if r['rank']) / n:.2f}"
        new.append(entry)
    with open(runs_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(old + new)

    lines = ["# M2: live retriever comparison", "",
             "| Setup | Language | n | Recall@1 | Recall@3 | Recall@5 | Recall@10 | MRR |",
             "|---|---|---|---|---|---|---|---|"]
    for r in old + new:
        lines.append(f"| {r['tag']} | {r['lang']} | {r['n']} | {r['R@1']} | {r['R@3']} | "
                     f"{r['R@5']} | {r['R@10']} | {r['MRR']} |")
    (OUT / "live_comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines))
    print(f"\nSaved run '{args.tag}' to {runs_path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--telugu", action="store_true", help="include Telugu questions (rewritten to English)")
    ap.add_argument("--multilingual", action="store_true", help="also test a multilingual embedding model")
    ap.add_argument("--stub", action="store_true", help="offline test mode (TF-IDF instead of MiniLM)")
    ap.add_argument("--live", action="store_true", help="evaluate the real retriever in src/retrieve.py")
    ap.add_argument("--tag", default="current", help="name of this setup in live mode")
    args = ap.parse_args()

    print("Loading and chunking PDFs...")
    chunks, _ = load_chunks()
    chunks = [c for c in chunks if not is_boilerplate(c["text"])]
    texts = [c["text"] for c in chunks]
    files = [c["file"] for c in chunks]
    all_files = sorted(set(files))
    print(f"{len(chunks)} chunks from {len(all_files)} documents")

    gold = [g for g in load_gold() if g["lang"] == "en" or args.telugu]
    cache_path = OUT / "rewrites_cache.json"
    OUT.mkdir(parents=True, exist_ok=True)
    rewrites = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    for g in gold:
        g["query"] = g["question"] if g["lang"] == "en" else english_query(g["question"], rewrites)
        g["labelled_files"] = label_to_files(g["source"], all_files)
        g["in_kb"] = any(answer_hit(t, g["answer"]) for t in texts)
    cache_path.write_text(json.dumps(rewrites, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.live:
        run_live(args, gold, texts)
        return

    embedder = TfidfStub(texts) if args.stub else Embedder(BASE_MODEL)
    doc_vecs = embedder.docs(texts)
    query_vecs = embedder.queries([g["query"] for g in gold])

    from rank_bm25 import BM25Okapi
    bm25 = BM25Okapi([tokens(t) for t in texts])

    multi_docs = multi_queries = None
    if args.multilingual and not args.stub:
        multi = Embedder(MULTI_MODEL)
        multi_docs = multi.docs(texts)
        multi_queries = multi.queries([g["question"] for g in gold])

    def top(scores):
        return list(np.argsort(-scores)[:CANDIDATES])

    methods = ["dense", "dense + crop filter", "BM25", "hybrid (RRF)", "hybrid + crop filter"]
    if multi_docs is not None:
        methods.append("dense multilingual (raw question)")

    rows = []
    for gi, g in enumerate(gold):
        dense = top(doc_vecs @ query_vecs[gi])
        keyword = top(bm25.get_scores(tokens(g["query"])))
        hybrid = rrf(dense, keyword)
        orders = {
            "dense": dense,
            "dense + crop filter": crop_filter(dense, files, g["query"]),
            "BM25": keyword,
            "hybrid (RRF)": hybrid,
            "hybrid + crop filter": crop_filter(hybrid, files, g["query"]),
        }
        if multi_docs is not None:
            orders["dense multilingual (raw question)"] = top(multi_docs @ multi_queries[gi])
        for name in methods:
            ranked = orders[name][:TOP]
            ans_rank = next((r for r, i in enumerate(ranked, 1) if answer_hit(texts[i], g["answer"])), None)
            file_rank = next((r for r, i in enumerate(ranked, 1) if files[i] in g["labelled_files"]), None)
            rows.append({"id": g["id"], "lang": g["lang"], "method": name, "in_kb": g["in_kb"],
                         "query": g["query"], "answer_rank": ans_rank or "", "file_rank": file_rank or ""})

    with open(OUT / "retrieval_per_question.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    def metrics(subset, key):
        ranks = [int(r[key]) if r[key] != "" else None for r in subset]
        n = len(ranks)
        out = {f"R@{k}": sum(1 for r in ranks if r and r <= k) / n for k in (1, 3, 5, 10)}
        out["MRR"] = sum(1 / r for r in ranks if r) / n
        return n, out

    report = ["# M2: Retrieval evaluation", "",
              "Hit = retrieved chunk contains the expected answer. Only gold questions whose answer "
              "exists in the knowledge base are scored (answer-level). File-level = the labelled "
              "source document appears in the top k.", ""]
    for lang, label in (("en", "English questions"), ("te", "Telugu questions (rewritten to English)")):
        if not any(r["lang"] == lang for r in rows):
            continue
        report += [f"## {label}", "", "| Method | n | Recall@1 | Recall@3 | Recall@5 | Recall@10 | MRR "
                   "| File Recall@5 |", "|---|---|---|---|---|---|---|---|"]
        for name in methods:
            sub = [r for r in rows if r["lang"] == lang and r["method"] == name and r["in_kb"]]
            allq = [r for r in rows if r["lang"] == lang and r["method"] == name]
            if not sub:
                continue
            n, m = metrics(sub, "answer_rank")
            _, f = metrics(allq, "file_rank")
            report.append(f"| {name} | {n} | {m['R@1']:.2f} | {m['R@3']:.2f} | {m['R@5']:.2f} | "
                          f"{m['R@10']:.2f} | {m['MRR']:.2f} | {f['R@5']:.2f} |")
        report.append("")
    skipped = [g["id"] for g in gold if not g["in_kb"]]
    if skipped:
        report.append("Not scored at answer level (expected answer text not found in any chunk, "
                      "check these gold rows): " + ", ".join(skipped))
    (OUT / "retrieval_summary.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    print(f"\nWritten to {OUT}")


if __name__ == "__main__":
    main()