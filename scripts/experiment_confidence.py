"""M-07 experiment: OCR-confidence-aware decision-making (OFFLINE REPLAY).

The production decision uses ONE confidence knob only: `ocr_min_confidence`
(0.30) filters weak OCR regions before matching; the decision engine itself
never looks at confidence. This experiment replays the STORED real OCR
outputs (outputs/raw_*.json, written by earlier evaluation runs) through the
matching/decision stack at several minimum-confidence floors and compares the
outcomes against the production default.

It is a MECHANISM experiment, not accuracy evidence:
  * the stored regions were already filtered at 0.30, so floors BELOW 0.30
    cannot be simulated (dropped regions are unrecoverable here);
  * ground truth is only known for the synthetic images and the two repo
    photos; the experiment reports outcome CHANGES, not accuracy.

The production default is NOT changed by this script. If a floor reduces
false suggestions without losing true ones, tuning it on the real tuning
split (once photos exist) would be the next step.

    python scripts/experiment_confidence.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from src.database.dataset_loader import DatasetLoader  # noqa: E402
from src.decision.decision_engine import decide  # noqa: E402
from src.matching.candidate_ranker import rank_candidates  # noqa: E402
from src.matching.matcher import Matcher  # noqa: E402
from src.ocr.text_detector import TextRegion  # noqa: E402

OUTPUTS = ROOT / "outputs"

# Known ground truth for the manually added repo photos (from the task brief).
KNOWN_TRUTH = {"test1": "AMOXICILLIN", "test2": "METRONIDAZOLE"}
FLOORS = (0.30, 0.45, 0.60, 0.75)


def synthetic_truth() -> dict[str, str]:
    manifest = ROOT / "dataset" / "synthetic_fa" / "manifest.csv"
    truth: dict[str, str] = {}
    if manifest.exists():
        with open(manifest, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                name = row.get("image_name") or ""
                if name.startswith("syn_fa_") and not (row.get("medicine_label") or "").startswith("__"):
                    truth[name] = row.get("medicine_label", "")
    return truth


def replay(regions: list[dict], matcher: Matcher, cfg: Config, floor: float) -> dict:
    kept = [r for r in regions if r.get("ocr_confidence", 0.0) >= floor]
    text_regions = [
        TextRegion(text=r["text"], ocr_confidence=r["ocr_confidence"], bounding_box=r.get("bounding_box"))
        for r in kept
    ]
    outcome = matcher.match(text_regions)
    ranked = rank_candidates(outcome.matches, cfg)
    decision = decide(ranked, [r.text for r in text_regions], cfg.match_threshold, config=cfg)
    return {
        "status": decision.status,
        "suggested_medicine": decision.suggested_medicine,
        "match_score": decision.match_score,
        "regions_kept": len(kept),
        "regions_total": len(regions),
    }


def main() -> int:
    raw_files = sorted(OUTPUTS.glob("raw_*.json"))
    if not raw_files:
        print("No outputs/raw_*.json files found; run an evaluation first.", file=sys.stderr)
        return 2

    cfg = Config()
    loader = DatasetLoader.from_config(cfg)
    dataset = loader.load()
    matcher = Matcher(dataset.labels, cfg, aliases=dataset.aliases)

    truth_map = synthetic_truth()
    report = {
        "experiment": "M-07 confidence-aware decision (offline replay of stored OCR outputs)",
        "note": "mechanism experiment - NOT accuracy evidence; floors below 0.30 not simulable",
        "floors": list(FLOORS),
        "images": [],
    }
    changes_by_floor: dict[float, int] = {floor: 0 for floor in FLOORS}
    compared = 0

    for path in raw_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        regions = data.get("regions") or []
        if not regions:
            continue
        image = path.stem.removeprefix("raw_")  # e.g. syn_fa_034_arabic_v5
        for suffix in ("_en_baseline", "_arabic_v5"):
            if image.endswith(suffix):
                image = image.removesuffix(suffix)
        truth = truth_map.get(image) or KNOWN_TRUTH.get(image, "")

        outcomes = {}
        for floor in FLOORS:
            outcomes[str(floor)] = replay(regions, matcher, cfg, floor)
        base = outcomes[str(FLOORS[0])]
        for floor in FLOORS[1:]:
            if outcomes[str(floor)]["suggested_medicine"] != base["suggested_medicine"]:
                changes_by_floor[floor] += 1
        compared += 1
        report["images"].append({
            "image": image,
            "known_truth": truth or None,
            "regions_total": base["regions_total"],
            "min_region_confidence": min(r.get("ocr_confidence", 0.0) for r in regions),
            "default_matches_truth": bool(truth) and base["suggested_medicine"] == truth,
            "outcomes": outcomes,
        })

    report["compared_images"] = compared
    report["suggestion_changes_by_floor"] = {str(k): v for k, v in changes_by_floor.items()}
    out_path = OUTPUTS / "experiment_confidence.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Replayed {compared} stored OCR outputs at floors {FLOORS}")
    for floor in FLOORS[1:]:
        print(f"  floor {floor:.2f}: suggestions changed on {changes_by_floor[floor]} image(s) vs 0.30")
    print(f"Report written to {out_path.relative_to(ROOT)}")
    print("Production default (0.30) unchanged; tune only on the real tuning split.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
