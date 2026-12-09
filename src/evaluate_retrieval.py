"""Measure retrieval against the cited source labels in the gold question sets.

Run:
    python src/evaluate_retrieval.py
    python src/evaluate_retrieval.py data/test_questions_telugu.csv
"""
import argparse
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from .config import DATA_DIR, TEST_QUESTIONS_CSV
    from .language import detect_language, rewrite_to_english
    from .retrieve import retrieve_documents
except ImportError:  # pragma: no cover - script execution support
    from config import DATA_DIR, TEST_QUESTIONS_CSV
    from language import detect_language, rewrite_to_english
    from retrieve import retrieve_documents


def _normalize_source(source: str) -> str:
    value = re.sub(r"\s+p\d+\b.*$", "", str(source).strip(), flags=re.IGNORECASE)
    value = re.sub(r"\(\d+\)", "", value)
    if value.casefold().endswith(".pdf"):
        value = Path(value).stem
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _source_labels(source: str) -> set[str]:
    if not source or str(source).strip().casefold() in {"none", "nan"}:
        return set()
    return {
        normalized
        for item in re.split(r"[;,|]", str(source))
        if (normalized := _normalize_source(item))
    }


def _is_relevant_source(candidate: str, gold_sources: set[str]) -> bool:
    normalized = _normalize_source(candidate)
    return any(
        normalized == gold or normalized.startswith(gold) or gold.startswith(normalized)
        for gold in gold_sources
    )


def retrieval_metrics(
    gold_sources: list[set[str]],
    ranked_sources: list[list[str]],
    ks: list[int],
) -> dict[str, float]:
    if len(gold_sources) != len(ranked_sources):
        raise ValueError("Gold-source and ranked-source lists must have equal lengths.")
    if any(k <= 0 for k in ks):
        raise ValueError("Every Recall@k value must use a positive k.")

    metrics = {}
    if not gold_sources:
        metrics["mrr"] = 0.0
        metrics.update({f"recall@{k}": 0.0 for k in ks})
        return metrics

    reciprocal_ranks = []
    recall_hits = {k: 0.0 for k in ks}
    for gold, ranked in zip(gold_sources, ranked_sources):
        first_relevant = next(
            (rank for rank, source in enumerate(ranked, start=1) if _is_relevant_source(source, gold)),
            None,
        )
        reciprocal_ranks.append(1.0 / first_relevant if first_relevant else 0.0)
        for k in ks:
            found = {
                _normalize_source(source)
                for source in ranked[:k]
                if _is_relevant_source(source, gold)
            }
            recall_hits[k] += min(1.0, len(found) / len(gold)) if gold else 0.0

    metrics["mrr"] = sum(reciprocal_ranks) / len(reciprocal_ranks)
    metrics.update({f"recall@{k}": hits / len(gold_sources) for k, hits in recall_hits.items()})
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate source retrieval with Recall@k and MRR.")
    parser.add_argument("csv", nargs="?", type=Path, default=TEST_QUESTIONS_CSV)
    parser.add_argument("--ks", nargs="+", type=int, default=[1, 3, 5])
    args = parser.parse_args()
    if not args.csv.exists():
        raise FileNotFoundError(f"Missing retrieval evaluation file: {args.csv}")

    questions = pd.read_csv(args.csv, encoding="utf-8-sig")
    required = {"id", "question", "expected_verdict", "source"}
    missing = required - set(questions.columns)
    if missing:
        raise ValueError(f"Evaluation CSV is missing required columns: {', '.join(sorted(missing))}")

    eligible = questions[
        questions["expected_verdict"].astype(str).str.upper().isin({"PASS", "BOUNDARY"})
    ]
    max_k = max(args.ks)
    details = []
    for _, row in eligible.iterrows():
        question = str(row["question"])
        language = detect_language(question, None)
        query = question if language == "en" else rewrite_to_english(question)
        sources = retrieve_documents(
            query,
            k=max_k,
            additional_queries=[question] if language in {"te", "hi"} else None,
        )
        details.append(
            {
                "id": row["id"],
                "question": question,
                "expected_source": row["source"],
                "retrieved_sources": " | ".join(source["file"] for source in sources),
                "ranked_sources": [source["file"] for source in sources],
                "gold_sources": _source_labels(row["source"]),
            }
        )
        print(
            f"{row['id']}: gold={row['source']} | "
            f"retrieved={', '.join(source['file'] for source in sources) or 'none'}"
        )

    metrics = retrieval_metrics(
        [item["gold_sources"] for item in details],
        [item["ranked_sources"] for item in details],
        args.ks,
    )
    print(f"\nEvaluated {len(details)} answerable/partially answerable questions.")
    for k in args.ks:
        print(f"Recall@{k}: {metrics[f'recall@{k}']:.3f}")
    print(f"MRR:       {metrics['mrr']:.3f}")

    output = DATA_DIR / f"retrieval_evaluation_results_{args.csv.stem}.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {key: value for key, value in item.items() if key not in {"ranked_sources", "gold_sources"}}
            for item in details
        ]
    ).to_csv(output, index=False, encoding="utf-8-sig")
    print(f"Details written to: {output}")


if __name__ == "__main__":
    main()
