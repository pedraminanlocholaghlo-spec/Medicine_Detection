"""Interactive demo: give a medicine photo, see the result.

    python scripts/demo.py                      # loop: pick / paste a path, see result
    python scripts/demo.py img1.jpg img2.jpg    # process these, then continue the loop

The demo uses EXACTLY the same pipeline and matching logic as the API and the
CLI (src.pipeline.MedicineRecognizer); it only formats the shared result for
the terminal. The result carries the three medicines.csv fields and the status,
plus optional debug output.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from src.pipeline import MedicineRecognizer  # noqa: E402

LINE = "-" * 60

_STATUS_TEXT = {
    "MATCHED": "matched against medicines.csv",
    "AMBIGUOUS": "ambiguous: several registered entries remain possible, none selected",
    "UNKNOWN": "unknown: no reliable match in medicines.csv",
}


def pick_file() -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askopenfilename(
            title="Choose a medicine image",
            filetypes=[("Images", "*.jpg *.jpeg *.png")],
        )
        root.destroy()
        return path
    except Exception as error:  # no GUI available
        print(f"(file chooser unavailable: {error})")
        return ""


def field(value, empty: str = "-") -> str:
    return value if value else empty


def show(result: dict) -> None:
    print(LINE)
    print(f"Status  : {result['status']} ({_STATUS_TEXT.get(result['status'], '')})")
    print(f"Name EN : {field(result['name_en'])}")
    print(f"Name FA : {field(result['name_fa'])}")
    print(f"Dose    : {field(result['dose'])}")
    debug = result.get("debug") or {}
    if debug:
        print("Text read from the image:")
        regions = debug.get("detected_regions") or []
        if regions:
            for region in regions:
                print(f"   - {region['text']}")
        else:
            print("   (nothing readable)")
    print(LINE)


def process(recognizer: MedicineRecognizer, path: str) -> None:
    path = path.strip().strip('"').strip("'")
    print(f"\nImage: {path}")
    try:
        result = recognizer.recognize(path, include_debug=True)
    except (ValueError, OSError) as error:
        print(f"Error: {error}")
        return
    show(result)


def main() -> int:
    print("Loading OCR model and medicines.csv (a few seconds, once) ...")
    recognizer = MedicineRecognizer(Config()).load()
    print(f"Ready. {len(recognizer.store)} medicine entries loaded.\n")

    for path in sys.argv[1:]:
        process(recognizer, path)

    while True:
        text = input("\nImage path (Enter = choose file, q = quit): ").strip()
        if text.lower() in {"q", "quit", "exit"}:
            return 0
        path = text or pick_file()
        if not path:
            continue
        process(recognizer, path)


if __name__ == "__main__":
    raise SystemExit(main())
