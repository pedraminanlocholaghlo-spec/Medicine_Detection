"""Evaluate the pipeline on SYNTHETIC Persian images (dataset/synthetic_fa).

These numbers are labeled SYNTHETIC everywhere and never mixed into real
accuracy. Rules: synthetic images are never used for the test split and are
reported separately.

M-05 / circular-evidence note: the proposed Persian aliases were derived from
the SAME label list as the synthetic images. "SYNTHETIC + proposed aliases"
therefore measures the MECHANISM (does the alias path work end-to-end?) and
is NOT independent accuracy evidence. Independent accuracy can only come
from real photos of medicines NOT involved in alias creation
(dataset/annotations/labels_fa.csv + negatives_fa.csv, both still empty).

    python scripts/evaluate_synthetic_fa.py \
        [--aliases dataset/annotations/aliases.csv] [--limit N] [--report path]

Run it twice to see the difference between production aliases (aliases.csv,
verified rows only) and the potential quality after the user verifies
aliases_proposed.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from src.pipeline import MedicineRecognizer  # noqa: E402

SYN_DIR = ROOT / "dataset" / "synthetic_fa"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SYNTHETIC Persian evaluation")
    parser.add_argument("--aliases", default=None, help="Alias CSV used for matching")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--report", default=str(ROOT / "outputs" / "eval_synthetic_fa.json"))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest_path = SYN_DIR / "manifest.csv"
    if not manifest_path.exists():
        print("Run scripts/make_synthetic_fa.py first.", file=sys.stderr)
        return 2

    with open(manifest_path, encoding="utf-8", newline="") as handle:
        rows = [r for r in csv.DictReader(handle) if r.get("medicine_label")]
    # The two pseudo-labels are OCR-reading probes, not accuracy samples.
    reading_probes = [r for r in rows if r["medicine_label"].startswith("__")]
    accuracy_rows = [r for r in rows if not r["medicine_label"].startswith("__")]
    if args.limit:
        accuracy_rows = accuracy_rows[: args.limit]

    config = Config()
    if args.aliases:
        config.aliases_path = Path(args.aliases)

    recognizer = MedicineRecognizer(config).load()
    print(f"SYNTHETIC evaluation on {len(accuracy_rows)} images "
          f"(aliases={args.aliases or 'config default (verified only)'}), "
          f"labels={len(recognizer.dataset)}\n")

    top1 = top3 = suggested = unknown = 0
    times: list[float] = []
    details = []
    for index, row in enumerate(accuracy_rows, start=1):
        result = recognizer.recognize(SYN_DIR / row["image_name"])
        candidates = result.get("candidates", [])
        truth = row["medicine_label"]
        hit = [c for c in candidates if c["medicine_label"] == truth]
        if hit and candidates[0]["medicine_label"] == truth:
            top1 += 1
        if hit and [c["medicine_label"] for c in candidates].index(truth) < 3:
            top3 += 1
        suggested += result["status"] == "SUGGESTED"
        unknown += result["status"] == "UNKNOWN"
        times.append(result["processing_time_ms"])
        details.append({
            "image_name": row["image_name"],
            "truth": truth,
            "persian_text": row["persian_text"],
            "status": result["status"],
            "top1": candidates[0]["medicine_label"] if candidates else None,
            "truth_rank": ([c["medicine_label"] for c in candidates].index(truth) + 1) if hit else None,
            "matched_alias": candidates[0].get("matched_alias") if candidates else None,
        })
        print(f"[{index}/{len(accuracy_rows)}] {row['image_name']} truth={truth} "
              f"top1={details[-1]['top1']} rank={details[-1]['truth_rank']} "
              f"({result['processing_time_ms']:.0f} ms)")

    n = len(accuracy_rows)

    def _relative(path) -> str:
        """L-06: report paths relative to the repo root, never absolute."""
        try:
            return str(Path(path).resolve().relative_to(ROOT))
        except ValueError:
            return Path(path).name

    summary = {
        "dataset": "synthetic_fa",
        "label": "SYNTHETIC - never counted as real accuracy (M-05: mechanism check only)",
        "aliases_file": _relative(args.aliases or config.aliases_path),
        "images": n,
        "top1_hit_rate": round(top1 / n, 4) if n else None,
        "top3_hit_rate": round(top3 / n, 4) if n else None,
        "suggestion_rate": round(suggested / n, 4) if n else None,
        "unknown_rate": round(unknown / n, 4) if n else None,
        "average_processing_time_ms": round(statistics.fmean(times), 1) if times else None,
        "max_processing_time_ms": round(max(times), 1) if times else None,
        "reading_probes": [
            {"image_name": r["image_name"], "persian_text": r["persian_text"]}
            for r in reading_probes
        ],
        "results": details,
    }
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n--- SYNTHETIC summary (aliases={args.aliases or 'verified-only default'}) ---")
    for key in ("images", "top1_hit_rate", "top3_hit_rate", "suggestion_rate",
                "unknown_rate", "average_processing_time_ms", "max_processing_time_ms"):
        print(f"{key:>28}: {summary[key]}")
    print(f"\nReport written to {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
