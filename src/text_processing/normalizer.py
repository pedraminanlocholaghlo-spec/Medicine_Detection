"""Text normalization for English and Persian (Farsi) OCR output.

Kept independent from matching: the matcher only consumes the functions
exported here, never re-implements normalization rules.

Normalization never modifies the stored raw OCR text. `ocr_corrected()`
produces an *additional* controlled variant (0 -> O and similar confusions)
that is searched alongside the original, never instead of it.

Persian rules (added without changing any English result):
  * Arabic-script letters and both digit families are kept, Latin is
    uppercased, punctuation still becomes a space, whitespace collapses.
  * Arabic Yeh `ي`/`ى` -> Persian `ی`, Arabic Kaf `ك` -> Persian `ک`,
    `ة` -> `ه`, hamza forms `أ إ ٱ` -> `ا` (`آ` is kept as is).
  * ZWNJ is treated like a space *before* comparison, so
    "آموکسی‌سیلین" and "آموکسی سیلین" produce the same compact key.
  * ZWJ, tatweel `ـ` and Arabic diacritics (harakat) are removed.
  * Persian digits `۰-۹` and Arabic-Indic digits `٠-٩` become ASCII `0-9`.
"""
from __future__ import annotations

import re
import unicodedata

# Characters that OCR commonly confuses inside alphabetic words.
_OCR_CONFUSIONS = {"0": "O", "1": "I", "5": "S", "8": "B"}

# Persian/Arabic letters and digits that survive normalization. The tatweel
# (U+0640) is removed earlier and lies outside both ranges. \u066E-\u06D5
# covers the Persian-specific letters پ چ ژ گ (U+067E/0686/0698/06AF) as well
# as Persian Kaf ک (U+06A9) and Persian Yeh ی (U+06CC).
_KEEP = "A-Z0-9\u0621-\u063F\u0641-\u064A\u066E-\u06D5"
_NON_KEEP = re.compile(f"[^{_KEEP}]+")

# Arabic diacritics (harakat, Quranic marks), plus ZWJ and tatweel.
_ARABIC_MARKS = re.compile("[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640\u200D]")

# Arabic-script variants unified to their Persian equivalents before comparison.
_UNIFY = str.maketrans({
    "\u064A": "\u06CC",  # Arabic Yeh ي -> Persian ی
    "\u0649": "\u06CC",  # Alef maksura ى -> Persian ی
    "\u0643": "\u06A9",  # Arabic Kaf ك -> Persian ک
    "\u0629": "\u0647",  # Teh marbuta ة -> ه
    "\u0623": "\u0627",  # Alef with hamza above أ -> ا
    "\u0625": "\u0627",  # Alef with hamza below إ -> ا
    "\u0671": "\u0627",  # Alef wasla ٱ -> ا
})

# Persian (U+06F0..U+06F9) and Arabic-Indic (U+0660..U+0669) digits -> ASCII.
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹" "٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

# Arabic decimal/thousands separators -> ASCII (used only by fold_arabic_script).
_NUM_SEP = str.maketrans({"\u066B": ".", "\u066C": ","})

# Arabic-script letter, used for script detection and RTL ordering.
_RTL_LETTER = re.compile("[\u0620-\u064A\u066E-\u06D5\u06FA-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")


def contains_rtl(text: str) -> bool:
    """True when the text contains at least one Arabic-script letter."""
    return bool(_RTL_LETTER.search(text or ""))


def detect_script(text: str) -> str:
    """Coarse script tag: "latin", "persian" (any Arabic script), "mixed" or "other"."""
    value = text or ""
    has_rtl = bool(_RTL_LETTER.search(value))
    has_latin = any("A" <= ch <= "Z" or "a" <= ch <= "z" for ch in value)
    if has_rtl and has_latin:
        return "mixed"
    if has_rtl:
        return "persian"
    if has_latin:
        return "latin"
    return "other"


def fold_arabic_script(text: str) -> str:
    """Unify script variants and digits but KEEP punctuation (. , / %).

    normalize_text() turns punctuation into spaces, which would destroy
    decimal points ("0.5 MG" -> "0 5 MG"). Strength extraction therefore
    works on this folded form of the RAW OCR text instead (v2.2.0).
    """
    value = unicodedata.normalize("NFKC", text or "").upper()
    value = value.replace("\u200C", " ")
    value = _ARABIC_MARKS.sub("", value)
    return value.translate(_UNIFY).translate(_DIGITS).translate(_NUM_SEP)


def normalize_text(text: str) -> str:
    """Uppercase, NFKC-normalize, strip punctuation and collapse whitespace.

    Persian/Arabic-script letters and digits are kept; see module docstring
    for the Persian-specific unification rules. ASCII-only input yields
    exactly the same output as the previous English-only implementation.
    """
    value = unicodedata.normalize("NFKC", text or "")
    value = value.upper()
    value = value.replace("–", "-").replace("—", "-")
    # ZWNJ behaves like a space (so both spellings of آموکسی‌سیلین match).
    value = value.replace("\u200C", " ")
    value = _ARABIC_MARKS.sub("", value)
    value = value.translate(_UNIFY).translate(_DIGITS)
    value = _NON_KEEP.sub(" ", value)
    return re.sub(r"\s+", " ", value).strip()


def compact_key(text: str) -> str:
    """Comparison key: letters and digits only (spaces/ZWNJ removed)."""
    return _NON_KEEP.sub("", normalize_text(text))


def is_meaningful_token(token: str) -> bool:
    """True for tokens longer than one character that contain a letter."""
    return len(token) >= 2 and any(ch.isalpha() for ch in token)


def tokenize(text: str, ignored: frozenset = frozenset(), protected: frozenset = frozenset()) -> list[str]:
    """Normalized tokens with dosage/packaging noise and pure numbers removed.

    Works for Latin and Arabic-script tokens alike; `ignored` must already
    contain *normalized* token forms (config.py normalizes its Persian set).

    `protected` holds medicine-name fragments derived from canonical labels
    and verified aliases (see dataset_loader.derive_protected_tokens). Those
    tokens bypass the noise/short/numeric filters so that "B12", "D3", "V",
    "CO" or "ب" survive when they are part of a real medicine name, while
    unrelated numeric OCR fragments ("500", "2027") are still dropped.
    """
    tokens = []
    for token in normalize_text(text).split():
        if token in protected:
            tokens.append(token)
            continue
        if token in ignored or not is_meaningful_token(token):
            continue
        digits = sum(ch.isdigit() for ch in token)
        if digits and digits / len(token) > 0.4:
            continue
        tokens.append(token)
    return tokens


def ocr_corrected(token: str) -> str:
    """Controlled OCR correction for a single token.

    Only applied to mostly alphabetic *Latin* tokens of at least four
    characters with at most 25% digits, so "B12", "500" or "MG" are never
    rewritten. Persian tokens contain non-[A-Z0-9] letters and therefore
    never receive the Latin digit->letter map.
    """
    if not re.fullmatch(r"[A-Z0-9]+", token):
        return token
    digits = sum(ch.isdigit() for ch in token)
    letters = len(token) - digits
    if digits == 0 or letters < 4 or digits / len(token) > 0.25:
        return token
    return "".join(_OCR_CONFUSIONS.get(ch, ch) for ch in token)


def corrected_tokens(tokens: list[str]) -> list[str]:
    return [ocr_corrected(token) for token in tokens]
