"""Generate dataset/annotations/aliases.csv (verified rows only) and
dataset/annotations/aliases_proposed.csv (machine-proposed, verified=no).

The Persian transliterations are MACHINE-PROPOSED standard INN spellings.
They may be wrong (see the task brief); every row in aliases_proposed.csv
carries verified=no and must be confirmed against real photos or by the user
before being promoted into aliases.csv.

The script also checks:
  * an alias key may not collide with a DIFFERENT canonical label key,
  * an alias key may not point to two different canonical labels.

M-03: the script NEVER silently overwrites verified aliases. If the existing
aliases.csv / aliases_proposed.csv differ from what would be generated
(typically because a user verified or edited rows), the script refuses and
exits with code 3. Pass --force to accept the destructive replacement.

    python scripts/make_alias_files.py
    python scripts/make_alias_files.py --force
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.text_processing.normalizer import compact_key, normalize_text  # noqa: E402

ANNOT = ROOT / "dataset" / "annotations"

# --- verified rows: evidence = real repo photo (machine-read) or the task brief ---
VERIFIED = [
    # ("آموکسی سیلین", "AMOXICILLIN"): required by the task brief; visible on
    # test1.jpg (human-readable), though too small/curved for OCR to read.
    ("آموکسی سیلین", "AMOXICILLIN"),
    # machine-read from test2.jpg by arabic_PP-OCRv5_mobile_rec:
    # 'مترونتدازول' 0.833 (Arabic Yeh spelling; normalization unifies it)
    ("مترونیدازول", "METRONIDAZOLE"),
    # machine-read from test2.jpg: 'متروماكس' 0.941 (brand Metromax)
    ("متروماکس", "METRONIDAZOLE"),
]

# --- machine-proposed transliterations (verified=no) ---
PROPOSED: dict[str, list[str]] = {
    "AMOXICILLIN": ["اموکسی سیلین", "آموکسی‌سیلین", "آموکسی سیلین 500"],
    "METRONIDAZOLE": ["مترونيدازول"],
    "ACETAMINOPHEN": ["استامینوفن", "استامینوفن 325"],
    "IBUPROFEN": ["ایبوبروفن", "ایبوپروفن"],
    "NAPROXEN": ["ناپروکسن", "ناپروکسین"],
    "DICLOFENAC": ["دیکلوفناک", "دیکلوفناک سدیم"],
    "CELECOXIB": ["سلکوکسیب", "سلیکوکسیب"],
    "MEFENAMIC ACID": ["اسید مفنامیک", "مفنامیک اسید"],
    "ASPIRIN": ["اسپرین", "آسیتیل سالیسیلیک اسید"],
    "KETOROLAC": ["کتورولاک", "کتورولاک ترومتامین"],
    "MELOXICAM": ["ملوکسیکام", "ملوکساکام"],
    "PIROXICAM": ["پیروکسیکام"],
    "TRAMADOL": ["ترامادول", "ترامادول هیدروکلراید"],
    "CODEINE": ["کدئین", "کدئین سولفات"],
    "AMOXICILLIN CLAVULANATE": ["آموکسی سیلین کلاوولانات", "آموکسی سیلین کلاوولانیک اسید"],
    "AZITHROMYCIN": ["آزیترومیسین", "ازیترومایسین"],
    "CLARITHROMYCIN": ["کلاریترومیسین", "کلاریترومایسین"],
    "ERYTHROMYCIN": ["اریترومیسین", "اریترومایسین"],
    "CEPHALEXIN": ["سفالکسین", "سفالکسین مونوهیدرات"],
    "CEFIXIME": ["سفیکسیم", "سفیکسیم تری‌هیدرات"],
    "CEFTRIAXONE": ["سفتریاکسون", "سفتیریاکسون"],
    "CEFUROXIME": ["سفوروکسیم", "سفوروکسیم اکسی‌تیل"],
    "CEFPODOXIME": ["سفپودوکسیم", "سفپودوکسیم پروکسیتیل"],
    "CIPROFLOXACIN": ["سیپروفلوکساسین", "سیپروفلوکساسین هیدروکلراید"],
    "LEVOFLOXACIN": ["لووفلوکساسین", "لووفلوکساسین"],
    "TINIDAZOLE": ["تینیدازول"],
    "DOXYCYCLINE": ["دوسی سیکلین", "دوسی‌سیکلین"],
    "CLINDAMYCIN": ["کلیندامایسین", "کلیندامایسین فسفات"],
    "CO-TRIMOXAZOLE": ["کو تریموکسازول", "کوتریموکسازول", "سولفامتاکسازول تری‌متوپریم"],
    "NITROFURANTOIN": ["نیتروفورانتوئین", "نیتروفورانتوین"],
    "FOSFOMYCIN": ["فسفومایسین", "فوسفومایسین"],
    "GENTAMICIN": ["جنتامایسین", "گنتامیسین"],
    "VANCOMYCIN": ["ونکومایسین", "وانکومایسین"],
    "MEROPENEM": ["مروپنم"],
    "PENICILLIN V": ["پنی سیلین وی"],
    "FLUCONAZOLE": ["فلوکونازول"],
    "CLOTRIMAZOLE": ["کلوتریمازول"],
    "TERBINAFINE": ["تربینافین"],
    "ACYCLOVIR": ["اسایکلوویر", "آسیکلوویر", "اسیکلور"],
    "VALACICLOVIR": ["والاسایکلوویر", "والاسیکلوویر"],
    "OMEPRAZOLE": ["امپرازول", "اومپرازول"],
    "PANTOPRAZOLE": ["پانتوپرازول", "پنتوپرازول"],
    "ESOMEPRAZOLE": ["اسومپرازول", "اِسومپرازول"],
    "LANSOPRAZOLE": ["لانسوپرازول"],
    "FAMOTIDINE": ["فاموتیدین"],
    "CIMETIDINE": ["سایمتیدین", "سیمتیدین"],
    "DOMPERIDONE": ["دومپریدون", "دومپریدون مالیات"],
    "METOCLOPRAMIDE": ["متوکلوپرامید", "متوکلوپراماید"],
    "ONDANSETRON": ["اوندانسترون", "اودانسترون"],
    "DIMENHYDRINATE": ["دیمن هیدرینات", "دیمن‌هیدرینات"],
    "HYOSCINE BUTYLBROMIDE": ["هیوسین بوتیل برومید", "هیوسین N بوتیل برومید"],
    "LOPERAMIDE": ["لوپرامید"],
    "BISACODYL": ["بیزاکودیول"],
    "LACTULOSE": ["لاکتولوز"],
    "POLYETHYLENE GLYCOL": ["پلی اتیلن گلیکول", "پلی‌اتیلن‌گلیکول", "ماکروگول"],
    "MESALAZINE": ["مسالازین", "مزالازین"],
    "LOSARTAN": ["لوزارتان", "لوزارتان پتاسیم"],
    "VALSARTAN": ["والزارتان", "والسارتان"],
    "TELMISARTAN": ["تلمیسارتان", "تلمیزارتان"],
    "CANDESARTAN": ["کاندرساتان", "کاندسارتان سی‌اکستیل"],
    "ENALAPRIL": ["انالاپریل", "انالاپریل مالیات"],
    "LISINOPRIL": ["لیزینوپریل"],
    "CAPTOPRIL": ["کاپتوپریل"],
    "AMLODIPINE": ["آملاودیپین", "املاودیپین"],
    "NIFEDIPINE": ["نیفدیپین"],
    "VERAPAMIL": ["وراپامیل", "وراپامیل هیدروکلراید"],
    "DILTIAZEM": ["دیلتیازم", "دیلیتیازم"],
    "METOPROLOL": ["متوپرولول", "متوپرولول تارترات"],
    "PROPRANOLOL": ["پروپرانولول", "پروپرانولول هیدروکلراید"],
    "ATENOLOL": ["آتنولول", "اتنولول"],
    "CARVEDILOL": ["کارودیلول", "کاروودیلیول"],
    "HYDROCHLOROTHIAZIDE": ["هیدروکلروتیازید", "هیدرو کلروتیازید"],
    "FUROSEMIDE": ["فوروزماید", "فوروسماید", "فروزماید"],
    "SPIRONOLACTONE": ["اسپیرونولاکتون", "سپیرونولاکتون"],
    "ATORVASTATIN": ["اتورواستاتین", "آتورواستاتین کلسیم"],
    "ROSUVASTATIN": ["روزوواستاتین", "روزوواستاتین کلسیم"],
    "SIMVASTATIN": ["سیمواستاتین"],
    "EZETIMIBE": ["ایزتیمیب", "اتزتیمیب"],
    "CLOPIDOGREL": ["کلوپیدوگرل", "کلوپیدوگرل بی‌سولفات"],
    "WARFARIN": ["وارفارین", "وارفارین سدیم"],
    "APIXABAN": ["آپیکسابان", "اپیکسابان"],
    "RIVAROXABAN": ["ریواروکسابان"],
    "DIGOXIN": ["دیگوکسین"],
    "ISOSORBIDE MONONITRATE": ["ایزوسوربید مونونیترات", "ایزوسوربید مونو نیترات"],
    "NITROGLYCERIN": ["نیتروگلیسرین"],
    "METFORMIN": ["متفورمین", "متفورمین هیدروکلراید"],
    "GLICLAZIDE": ["گلی کلازید", "گلی‌کلازید"],
    "GLIMEPIRIDE": ["گلی مپرید", "گلی‌مپرید"],
    "SITAGLIPTIN": ["ستاگلیپتین", "سیتاگلیپتین"],
    "LINAGLIPTIN": ["لیناگلیپتین"],
    "EMPAGLIFLOZIN": ["امپاگلیفلوزین", "اِمپاگلیفلوزین"],
    "DAPAGLIFLOZIN": ["داپاگلیفلوزین"],
    "INSULIN GLARGINE": ["انسولین گلارژین", "انسولین گلارجین"],
    "INSULIN ASPART": ["انسولین آسپارت", "انسولین اسپارت"],
    "LEVOTHYROXINE": ["لووتیروکسین", "لوتیروکسین سدیم"],
    "METHIMAZOLE": ["متیمازول", "میثیمازول"],
    "PREDNISOLONE": ["پردنیزولون", "پردنیزولون استات"],
    "PREDNISONE": ["پردنیزون"],
    "DEXAMETHASONE": ["دگزامتازون", "دگزامتازون سدیم فسفات"],
    "HYDROCORTISONE": ["هیدروکورتیزون", "هیدروکورتیزون استات"],
    "METHYLPREDNISOLONE": ["متیل پردنیزولون", "متیل‌پردنیزولون"],
    "CETIRIZINE": ["ستیریزین", "سیتریزین", "ستیریزین هیدروکلراید"],
    "LORATADINE": ["لوراتادین"],
    "FEXOFENADINE": ["فکسوفنادین"],
    "DESLORATADINE": ["دزلوراتادین", "دس لوراتادین"],
    "CHLORPHENIRAMINE": ["کلرفنیرامین", "کلرفنیرامین مالیات"],
    "MONTELUKAST": ["مونتلوکاست", "مونتلوکاست سدیم"],
    "SALBUTAMOL": ["سالبوتامول"],
    "TERBUTALINE": ["تربوتالین"],
    "BUDESONIDE": ["بودوزوناید", "بودسوناید"],
    "FLUTICASONE": ["فلوتیکازون", "فلوتیکازون پروپیونات"],
    "BECLOMETASONE": ["بکلومتازون", "بکلومتازون دی‌پروپیونات"],
    "IPRATROPIUM": ["ایپراتروپیوم", "ایپراطروپیوم"],
    "TIOTROPIUM": ["تیوتروپیوم"],
    "THEOPHYLLINE": ["تئوفیلین"],
    "ACETYLCYSTEINE": ["استیل سیستئین", "استیل‌سیستئین", "ان استیل سیستئین"],
    "BROMHEXINE": ["بروم هگزین", "بروم‌هگزین"],
    "GUAIFENESIN": ["گایافنزین", "گوایافنزین"],
    "SERTRALINE": ["سرترالین", "سرترالین هیدروکلراید"],
    "FLUOXETINE": ["فلوکستین", "فلوکستین هیدروکلراید"],
    "CITALOPRAM": ["سیتالوپرام"],
    "ESCITALOPRAM": ["اس‌سیتالوپرام", "اس سیتالوپرام", "اسکتالوپرام"],
    "VENLAFAXINE": ["ونلافاکسین", "ونلافقسین"],
    "DULOXETINE": ["دولوکستین", "دولوکستین هیدروکلراید"],
    "AMITRIPTYLINE": ["امی تریپتیلین", "آمی‌تریپتیلین"],
    "MIRTAZAPINE": ["میرتازاپین"],
    "BUPROPION": ["بوپروپیون", "بوپروپیون هیدروکلراید"],
    "ALPRAZOLAM": ["الپرازولام", "آلپرازولام"],
    "DIAZEPAM": ["دیازپام"],
    "CLONAZEPAM": ["کلونازپام"],
    "ZOLPIDEM": ["زولپیدم", "زولپیدم تارترات"],
    "MELATONIN": ["ملاتونین"],
    "SODIUM VALPROATE": ["سدیم والپروات", "والپروات سدیم"],
    "CARBAMAZEPINE": ["کاربامازپین"],
    "LEVETIRACETAM": ["لوتیراستام", "لووتیراستام"],
    "LAMOTRIGINE": ["لاموتریژین", "لاموتریجین"],
    "PHENYTOIN": ["فنی توئین", "فنی‌توئین"],
    "GABAPENTIN": ["گاباپنتین"],
    "PREGABALIN": ["پرگابالین"],
    "TOPIRAMATE": ["توپیرامات"],
    "PARACETAMOL": ["پاراستامول", "پارا ستامول"],
    "VITAMIN D3": ["ویتامین دی 3", "ویتامین D3"],
    "CHOLECALCIFEROL": ["کولکاسیفرول", "کول کلسی فرول"],
    "CALCIUM CARBONATE": ["کربنات کلسیم", "کلسیم کربنات"],
    "CALCIUM + VITAMIN D": ["کلسیم ویتامین دی", "کلسیم + ویتامین D"],
    "FERROUS SULFATE": ["سولفات آهن", "فروس سولفات"],
    "FOLIC ACID": ["اسید فولیک", "فولیک اسید"],
    "CYANOCOBALAMIN": ["سیانوکوبالامین", "سیانو کوبالامین"],
    "VITAMIN B1": ["ویتامین ب 1"],
    "VITAMIN B6": ["ویتامین ب 6", "پیریدوکسین"],
    "VITAMIN B12": ["ویتامین ب 12"],
    "ZINC SULFATE": ["سولفات روی", "زینک سولفات"],
    "MAGNESIUM OXIDE": ["منیزیم اکسید", "اکسید منیزیم"],
    "POTASSIUM CHLORIDE": ["پتاسیم کلراید", "کلرید پتاسیم"],
    "ORAL REHYDRATION SALTS": ["او آر اس", "محلول خوراکی ریهیدراسیون"],
    "THIAMINE": ["تیامین"],
    "ASCORBIC ACID": ["اسید اسکوربیک", "ویتامین ث"],
    "ALLOPURINOL": ["آلوپورینول", "الوپورینول"],
    "COLCHICINE": ["کلشیسین", "کولشیسین"],
    "FEBUXOSTAT": ["فبوکسوستات", "فبوکسو استات"],
    "TAMSULOSIN": ["تامسولوسین", "تامسولوسین هیدروکلراید"],
    "FINASTERIDE": ["فیناستراید"],
    "DUTASTERIDE": ["دوتراستراید", "دوتاستراید"],
    "SILDENAFIL": ["سیلدنافیل", "سیلدنافیل سیترات"],
    "TADALAFIL": ["تادالافیل"],
    "ETHINYLESTRADIOL + LEVONORGESTREL": ["اتینیل استرادیول لوونورژسترل", "اتینیل‌استرادیول + لوونورژسترل"],
    "PROGESTERONE": ["پروژسترون"],
    "MEDROXYPROGESTERONE": ["مدروکسی پروژسترون", "مدروکسی‌پروژسترون استات"],
    "TRANEXAMIC ACID": ["اسید ترانکسامیک", "ترانکسامیک اسید"],
    "IRON SUCROSE": ["ساکروز آهن", "اهن ساکروز"],
    "ENOXAPARIN": ["انوکساپارین", "انوکساپارین سدیم"],
    "HEPARIN": ["هپارین"],
    "METHOTREXATE": ["متوترکسات", "متوتروکسات"],
    "AZATHIOPRINE": ["آزاتیوپرین", "ازاتیوپرین"],
    "HYDROXYCHLOROQUINE": ["هیدروکسی کلروکین", "هیدروکسی‌کلروکین"],
    "CYCLOSPORINE": ["سیکلوسپورین", "سایکلوسپورین"],
    "MYCOPHENOLATE MOFETIL": ["میکوفنولات موفتیل", "موفنولات موفتیل"],
    "LATANOPROST": ["لاتانوپروست"],
    "TIMOLOL": ["تیمولول", "تیمولول مالیات"],
    "ARTIFICIAL TEARS": ["اشک مصنوعی", "قطره اشک مصنوعی"],
    "CHLORAMPHENICOL": ["کلرامفنیکول", "کلورامفنیکول"],
    "TOBRAMYCIN": ["توبرامایسین", "توبرامیسین"],
    "BETAHISTINE": ["بتاهیستین", "بتاهیستین دی‌هیدروکلراید"],
    "MECLIZINE": ["مکلایزین", "مکلایزین هیدروکلراید"],
    "CINNARIZINE": ["سیناریزین"],
    "SUMATRIPTAN": ["سوماتریپتان"],
    "RIZATRIPTAN": ["ریزاتریپتان"],
    "RIFAMPICIN": ["ریفامپین", "ریفامپیسین"],
    "ISONIAZID": ["ایزونیازید"],
    "PYRAZINAMIDE": ["پیرازینامید"],
    "ETHAMBUTOL": ["اتامبوتول", "اتامبوتول هیدروکلراید"],
    "ARTEMETHER + LUMEFANTRINE": ["آرتمتر لومفانترین", "آرتمیتر + لومفانترین"],
}


def _read_rows(path: Path, columns: int = 2) -> set[tuple]:
    """Existing rows of a CSV (alias, [medicine_label, [verified]]) as tuples."""
    if not path.exists():
        return set()
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows: set[tuple] = set()
        for row in csv.DictReader(handle):
            alias = (row.get("alias") or "").strip()
            if not alias:
                continue
            if columns >= 2:
                label = (row.get("medicine_label") or "").strip()
                rows.add((alias, label) if columns == 2 else (alias, label, (row.get("verified") or "").strip()))
        return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate verified + proposed alias files")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Destructively replace existing alias files (M-03 guard bypass)",
    )
    args = parser.parse_args()

    labels = {}
    with open(ANNOT / "labels.csv", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            name = (row.get("medicine_label") or "").strip()
            if name:
                labels[compact_key(normalize_text(name))] = name

    # --- collision checks -------------------------------------------------
    problems: list[str] = []
    seen_alias_key: dict[str, str] = {}
    all_rows: list[tuple[str, str, str]] = []

    rows_with_flags: list[tuple[str, str, str]] = [
        (alias, label, "yes") for alias, label in VERIFIED
    ]
    rows_with_flags.extend((a, label, "no") for label, aliases in PROPOSED.items() for a in aliases)
    for alias, label, verified in rows_with_flags:
        alias_norm = normalize_text(alias)
        key = compact_key(alias_norm)
        if not key:
            problems.append(f"empty key for alias {alias!r}")
            continue
        canonical_key = compact_key(normalize_text(label))
        if canonical_key not in labels:
            problems.append(f"alias {alias!r} points to unknown label {label!r}")
        if key in labels and labels[key] != label:
            problems.append(
                f"alias {alias!r} key collides with DIFFERENT label {labels[key]!r} (wanted {label!r})"
            )
        if key in seen_alias_key and seen_alias_key[key] != label:
            problems.append(
                f"alias {alias!r} maps to both {seen_alias_key[key]!r} and {label!r}"
            )
        if key in seen_alias_key and seen_alias_key[key] == label:
            continue  # duplicate key, same canonical: keep the first row only
        seen_alias_key[key] = label
        all_rows.append((alias_norm, label, verified))

    if problems:
        print("PROBLEMS FOUND:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2

    # --- M-03: never silently overwrite user-verified data ----------------
    planned_verified = {(alias, label) for alias, label, verified in all_rows if verified == "yes"}
    planned_proposed = {(alias, label) for alias, label, _ in all_rows}
    guards = []
    existing_verified = _read_rows(ANNOT / "aliases.csv")
    if existing_verified - planned_verified:
        lost = existing_verified - planned_verified
        guards.append(
            f"aliases.csv would LOSE {len(lost)} existing row(s) not generated by this script, "
            f"e.g. {sorted(lost)[0][0]!r}; verify them and add them to VERIFIED first."
        )
    existing_proposed = _read_rows(ANNOT / "aliases_proposed.csv", columns=3)
    promoted = set(existing_proposed) - set(all_rows)
    if promoted:
        guards.append(
            f"aliases_proposed.csv contains {len(promoted)} row(s) not generated by this script "
            f"(probably user-verified), e.g. {sorted(promoted)[0][0]!r}; "
            "promote them into VERIFIED in this script instead."
        )
    if guards and not args.force:
        print("REFUSING to overwrite (M-03). Existing alias data differs from generated output:", file=sys.stderr)
        for guard in guards:
            print(f"  - {guard}", file=sys.stderr)
        print("Re-run with --force to accept the replacement.", file=sys.stderr)
        return 3

    # --- write files -------------------------------------------------------
    with open(ANNOT / "aliases.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["alias", "medicine_label"])
        for alias, label, verified in all_rows:
            if verified == "yes":
                writer.writerow([alias, label])

    with open(ANNOT / "aliases_proposed.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["alias", "medicine_label", "verified"])
        for alias, label, verified in all_rows:
            writer.writerow([alias, label, verified])

    n_proposed = sum(1 for _, _, v in all_rows if v == "no")
    n_verified = sum(1 for _, _, v in all_rows if v == "yes")
    print(f"aliases.csv: {n_verified} verified rows")
    print(f"aliases_proposed.csv: {n_proposed} proposed rows (verified=no)")
    covered = {label for _, label, _ in all_rows}
    missing = sorted(set(labels.values()) - covered)
    print(f"labels covered: {len(covered & set(labels.values()))}/{len(labels)}")
    if missing:
        print("labels without any alias row:", ", ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
