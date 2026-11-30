"""Phase 1: compare OCR recognizers on the same images.

Runs the project's PaddleOCRExtractor twice per image with the SAME detector
but two different recognizers:
  * baseline : en_PP-OCRv3_mobile_rec      (current config)
  * arabic   : arabic_PP-OCRv5_mobile_rec  (candidate)

Usage:
    python scripts/compare_ocr.py dataset/images/test1.jpg [more.jpg ...] \
        [--save-dir outputs]

Only prints and saves raw JSON; it never changes config.py.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from src.ocr.text_extractor import PaddleOCRExtractor  # noqa: E402
from src.preprocessing import image_processor as ip  # noqa: E402

BASELINE_REC = "en_PP-OCRv3_mobile_rec"
CANDIDATE_REC = "arabic_PP-OCRv5_mobile_rec"


def run_once(config: Config, image_path: Path, runs: int = 1) -> dict:
    image = ip.load_image(image_path)
    processed, ops = ip.preprocess(image, config)
    extractor = PaddleOCRExtractor(config.ocr_language, config.ocr_min_confidence, config).load()
    timings = []
    regions = []
    for _ in range(runs):
        started = time.perf_counter()
        regions = extractor.extract(processed)
        timings.append((time.perf_counter() - started) * 1000)
    return {
        "image": image_path.name,
        "rec_model": config.ocr_rec_model,
        "det_model": config.ocr_det_model,
        "regions": [r.to_dict() for r in regions],
        "region_count": len(regions),
        "inference_ms_first": round(timings[0], 1),
        "inference_ms_all": [round(t, 1) for t in timings],
        "raw": extractor.last_raw_output,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare baseline vs arabic recognizer")
    parser.add_argument("images", nargs="+")
    parser.add_argument("--runs", type=int, default=2, help="Timed runs per model per image")
    parser.add_argument("--save-dir", default=str(ROOT / "outputs"))
    args = parser.parse_args()

    save_dir = Path(args.save_dir)
    save_dir.mkdir(parents=True, exist_ok=True)

    for image_path in [Path(p) for p in args.images]:
        results = {}
        for tag, rec in (("en_baseline", BASELINE_REC), ("arabic_v5", CANDIDATE_REC)):
            config = Config()
            config.ocr_rec_model = rec
            print(f"\n=== {image_path.name} | rec={rec} ===")
            result = run_once(config, image_path, runs=args.runs)
            results[tag] = result
            print(f"inference ms (runs): {result['inference_ms_all']}")
            for region in result["regions"]:
                print(
                    f"  {region['ocr_confidence']:.3f}  {region['bounding_box']}  {region['text']!r}"
                )
            out = save_dir / f"raw_{image_path.stem}_{tag}.json"
            out.write_text(
                json.dumps(
                    {"rec_model": rec, "det_model": config.ocr_det_model,
                     "regions": result["regions"], "inference_ms_all": result["inference_ms_all"]},
                    ensure_ascii=False, indent=2,
                ),
                encoding="utf-8",
            )
            print(f"saved: {out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
