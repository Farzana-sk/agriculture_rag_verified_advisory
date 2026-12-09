"""M3: speech-to-text evaluation (WER, CER, chrF, latency) on recorded farmer questions.

Folder layout (put teammates' recordings here):
    data/voice_test/T01.m4a  Q03.wav  H02.mp3 ...
    data/voice_test/references.csv     columns: id,language,reference
        id        = file name without extension (T01, Q03, H02)
        language  = te | en | hi
        reference = the exact text that was read aloud

Run:
    python src\\asr_eval.py
    python src\\asr_eval.py --dir data\\voice_test --tag whisper_turbo
    python src\\asr_eval.py --no-hint     # auto-detect, no language hint (compare)

Outputs:
    data/evaluation_results_asr.csv   one row per recording
    docs/m3/asr_results.md            per-language summary table
"""
import argparse
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

AUDIO_EXTS = (".m4a", ".wav", ".mp3", ".ogg", ".webm", ".mp4", ".flac", ".opus", ".aac")
ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- metrics
def normalize(text: str) -> str:
    """NFC, casefold, drop punctuation/symbols, collapse whitespace."""
    text = unicodedata.normalize("NFC", text or "").casefold()
    kept = [" " if unicodedata.category(ch)[0] in "PSZ" or ch.isspace() else ch for ch in text]
    return " ".join("".join(kept).split())


def _edit_distance(ref: list, hyp: list) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def wer(reference: str, hypothesis: str) -> float:
    ref, hyp = normalize(reference).split(), normalize(hypothesis).split()
    if not ref:
        return 0.0 if not hyp else 1.0
    return _edit_distance(ref, hyp) / len(ref)


def cer(reference: str, hypothesis: str) -> float:
    ref, hyp = list(normalize(reference).replace(" ", "")), list(normalize(hypothesis).replace(" ", ""))
    if not ref:
        return 0.0 if not hyp else 1.0
    return _edit_distance(ref, hyp) / len(ref)


def _ngrams(chars: str, n: int) -> Counter:
    return Counter(chars[i : i + n] for i in range(len(chars) - n + 1))


def chrf(reference: str, hypothesis: str, max_n: int = 6, beta: float = 2.0) -> float:
    """chrF (character n-gram F-score, 0-100), whitespace ignored, as in sacreBLEU."""
    ref = normalize(reference).replace(" ", "")
    hyp = normalize(hypothesis).replace(" ", "")
    if not ref and not hyp:
        return 100.0
    if not ref or not hyp:
        return 0.0
    precisions, recalls = [], []
    for n in range(1, max_n + 1):
        r, h = _ngrams(ref, n), _ngrams(hyp, n)
        if not r or not h:
            continue
        overlap = sum((r & h).values())
        precisions.append(overlap / sum(h.values()))
        recalls.append(overlap / sum(r.values()))
    if not precisions:
        return 0.0
    p, r = sum(precisions) / len(precisions), sum(recalls) / len(recalls)
    if p + r == 0:
        return 0.0
    return 100.0 * (1 + beta**2) * p * r / (beta**2 * p + r)


# ---------------------------------------------------------------- runner
def find_audio(folder: Path, file_id: str) -> Path | None:
    for ext in AUDIO_EXTS:
        for candidate in (folder / f"{file_id}{ext}", folder / f"{file_id}{ext.upper()}"):
            if candidate.exists():
                return candidate
    return None


def run(args) -> None:
    from stt import transcribe_audio_file  # imported late so metrics work without Groq

    folder = Path(args.dir)
    refs = pd.read_csv(args.refs or folder / "references.csv", dtype=str).fillna("")
    missing_cols = {"id", "language", "reference"} - set(refs.columns)
    if missing_cols:
        sys.exit(f"references.csv is missing columns: {sorted(missing_cols)}")

    rows, skipped = [], []
    for item in refs.itertuples():
        audio = find_audio(folder, item.id.strip())
        if audio is None:
            skipped.append(item.id)
            continue
        lang = item.language.strip().lower()
        started = time.perf_counter()
        try:
            out = transcribe_audio_file(audio, None if args.no_hint else lang)
            text, error = out["text"], ""
        except Exception as exc:  # keep going; one bad file must not stop the run
            text, error = "", f"{type(exc).__name__}: {exc}"
        latency = time.perf_counter() - started
        rows.append(
            {
                "id": item.id, "language": lang, "file": audio.name,
                "reference": item.reference, "hypothesis": text,
                "wer": round(wer(item.reference, text), 4),
                "cer": round(cer(item.reference, text), 4),
                "chrf": round(chrf(item.reference, text), 2),
                "latency_s": round(latency, 2), "error": error,
            }
        )
        print(f"[{item.id}] {lang} WER={rows[-1]['wer']:.2f} chrF={rows[-1]['chrf']:.1f} {latency:.1f}s {error}")

    if not rows:
        sys.exit(f"No recordings found in {folder}. Skipped ids: {skipped}")

    df = pd.DataFrame(rows)
    out_csv = ROOT / "data" / f"evaluation_results_asr{('_' + args.tag) if args.tag else ''}.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")

    ok = df[df["error"] == ""]
    summary = (
        ok.groupby("language")
        .agg(n=("id", "count"), WER=("wer", "mean"), CER=("cer", "mean"),
             chrF=("chrf", "mean"), latency=("latency_s", "mean"))
        .round(3)
    )
    overall = ok[["wer", "cer", "chrf", "latency_s"]].mean().round(3)

    lines = [
        "# M3 - Speech-to-text evaluation", "",
        f"Model: Groq Whisper (`whisper-large-v3-turbo`). Language hint: {'off (auto-detect)' if args.no_hint else 'on'}.",
        f"Recordings evaluated: {len(ok)} of {len(refs)} listed; failed: {len(df) - len(ok)}; no audio file: {len(skipped)}.", "",
        "| Language | n | WER | CER | chrF | Mean latency (s) |", "|---|---|---|---|---|---|",
    ]
    for lang, r in summary.iterrows():
        lines.append(f"| {lang} | {int(r.n)} | {r.WER:.3f} | {r.CER:.3f} | {r.chrF:.1f} | {r.latency:.2f} |")
    lines.append(f"| all | {len(ok)} | {overall['wer']:.3f} | {overall['cer']:.3f} | {overall['chrf']:.1f} | {overall['latency_s']:.2f} |")
    lines += ["", "WER/CER are fractions (lower is better); chrF is 0-100 (higher is better).",
              "Text is NFC-normalised, case-folded, punctuation removed before scoring.", ""]
    worst = ok.sort_values("wer", ascending=False).head(5)
    lines += ["## Five worst recordings", "", "| id | WER | reference | hypothesis |", "|---|---|---|---|"]
    for r in worst.itertuples():
        lines.append(f"| {r.id} | {r.wer:.2f} | {r.reference} | {r.hypothesis} |")
    if skipped:
        lines += ["", f"No audio found for: {', '.join(skipped)}"]

    out_md = ROOT / "docs" / "m3" / "asr_results.md"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved {out_csv}\nSaved {out_md}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(ROOT / "data" / "voice_test"))
    ap.add_argument("--refs", default=None, help="CSV path (default: <dir>/references.csv)")
    ap.add_argument("--tag", default="", help="suffix for the results CSV")
    ap.add_argument("--no-hint", action="store_true", help="send no language hint (auto-detect)")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
