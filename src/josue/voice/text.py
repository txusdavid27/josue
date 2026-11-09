"""Text preparation for speech: pronunciation, numbers as words, cleanup, splitting."""
from __future__ import annotations

import json
import os
import re
from typing import Dict, Iterator, List, Tuple

from .clock import MONTHS, number_words

DEFAULT_PRONUNCIATIONS: Dict[str, str] = {
    "TONY": "Toni",
    "Tony": "Toni",
    "JOSUÉ": "Josué",
    "Technically Overqualified, Naturally Yours": "Téknicali Overcuálifaid, Náchurali Yors",
    "OK": "okey",
    "ok": "okey",
    "Wi-Fi": "uaifai",
    "wifi": "uaifai",
    "email": "imeil",
    "online": "onlain",
    "software": "sóftuer",
    "hardware": "járduer",
    "app": "ap",
    "apps": "aps",
    "Java": "Yava",
    "JavaScript": "Yavascript",
    "Python": "Páiton",
    "SQL": "es cu ele",
    "API": "a pe i",
    "JSON": "yeison",
    "null": "nul",
    "GitHub": "guit jab",
    "Google": "Gúgol",
    "YouTube": "Yutub",
    "WhatsApp": "Guatsap",
    "IA": "i a",
    "km": "kilómetros",
    "kg": "kilos",
    "°C": " grados",
    "°": " grados",
}


def _decimal(match: "re.Match") -> str:
    whole, frac = match.group(1), match.group(2)
    if frac.startswith("0"):
        frac_words = " ".join(number_words(int(d)) for d in frac)
    else:
        frac_words = number_words(int(frac))
    return f"{number_words(int(whole))} coma {frac_words}"


def _time(match: "re.Match") -> str:
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 24 or minutes > 59:
        return match.group(0)
    if minutes == 0:
        return f"{number_words(hours)} en punto"
    if minutes == 30:
        return f"{number_words(hours)} y media"
    return f"{number_words(hours)} y {number_words(minutes)}"


_NUMBER = r"(\d+(?:[.,]\d+)?)"

_ABBREVIATION_WORDS = [
    (r"\bEE\.\s?UU\.", "Estados Unidos"), (r"\bp\.\s?ej\.", "por ejemplo"),
    (r"\betc\.", "etcétera"), (r"\bvs\.?(?=\s)", "versus"), (r"\bSr\.", "señor"),
    (r"\bSra\.", "señora"), (r"\bSrta\.", "señorita"), (r"\bDr\.", "doctor"),
    (r"\bDra\.", "doctora"), (r"\bUd\.", "usted"), (r"\bUds\.", "ustedes"),
    (r"\baprox\.", "aproximadamente"), (r"\bnúm\.", "número"), (r"\bkm/h\b", "kilómetros por hora"),
    (r"\bm/s\b", "metros por segundo"), (r"\bGB\b", "gigas"), (r"\bMB\b", "megas"),
]
_ORDINALS = {"1": "primer", "2": "segund", "3": "tercer", "4": "cuart", "5": "quint",
             "6": "sext", "7": "séptim", "8": "octav", "9": "noven", "10": "décim"}
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def roman_to_int(numeral: str) -> int:
    total = 0
    for index, char in enumerate(numeral):
        value = _ROMAN[char]
        following = _ROMAN[numeral[index + 1]] if index + 1 < len(numeral) else 0
        total += -value if value < following else value
    return total


def _ordinal(match: "re.Match") -> str:
    stem = _ORDINALS.get(match.group(1))
    if not stem:
        return number_words(int(match.group(1)))
    feminine = match.group(2) in ("ª", "a", "ra")
    if stem in ("primer", "tercer"):
        return stem + ("a" if feminine else "o")
    return stem + ("a" if feminine else "o")


def _date(match: "re.Match") -> str:
    day, month, year = int(match.group(1)), int(match.group(2)), match.group(3)
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return match.group(0)
    words = f"{'primero' if day == 1 else number_words(day)} de {MONTHS[month - 1]}"
    if year:
        year_number = int(year) if len(year) == 4 else 2000 + int(year)
        words += f" de {number_words(year_number)}"
    return words


def _clock_suffix(match: "re.Match") -> str:
    hour = int(match.group(1))
    minutes = match.group(2)
    period = match.group(3).lower().replace(".", "").replace(" ", "")
    words = "la una" if hour % 12 == 1 else f"las {number_words(hour % 12 or 12)}"
    if minutes and int(minutes):
        words += f" y {number_words(int(minutes))}"
    if period == "am":
        return words + (" de la mañana" if hour >= 6 else " de la madrugada")
    return words + (" de la tarde" if hour < 8 or hour == 12 else " de la noche")


def _url(match: "re.Match") -> str:
    url = re.sub(r"^https?://", "", match.group(0)).rstrip("/")
    url = url.replace("www.", "")
    return " ".join(url.replace(".", " punto ").replace("/", " barra ").split())


def _email(match: "re.Match") -> str:
    user, domain = match.group(1), match.group(2)
    user = user.replace(".", " punto ").replace("_", " guion bajo ")
    return f"{user} arroba {domain.replace('.', ' punto ')}"


def normalize_symbols(text: str) -> str:
    """Abbreviations, dates, URLs, e-mails, ordinals and symbols as spoken Spanish."""
    for pattern, spoken in _ABBREVIATION_WORDS:
        text = re.sub(pattern, spoken, text)
    text = re.sub(r"\b([\w.+-]+)@([\w-]+(?:\.[\w-]+)+)\b", _email, text)
    text = re.sub(r"\b(?:https?://|www\.)[^\s,;]+|\b[\w-]+\.(?:com|org|net|io|dev|mx|es|co)(?:/[^\s,;]*)?",
                  _url, text)
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b", _date, text)
    text = re.sub(r"(?:\b(?:las|la)\s+)?\b(\d{1,2})(?::(\d{2}))?\s?([ap]\.?\s?m\.?)(?!\w)",
                  _clock_suffix, text,
                  flags=re.IGNORECASE)
    text = re.sub(r"\b(\d{1,2})\s?(º|ª|ro|ra|do|da|to|ta|vo|va|no|na|mo|ma)\b", _ordinal, text)
    text = re.sub(r"\b(siglo|siglos|capítulo|tomo|fase|parte|nivel)\s+([IVXLC]{1,6})\b",
                  lambda m: f"{m.group(1)} {number_words(roman_to_int(m.group(2)))}", text,
                  flags=re.IGNORECASE)
    text = re.sub(r"(?<!\w)#(\w+)", r"hashtag \1", text)
    text = re.sub(r"(\d)\s?[xX×]\s?(\d)", r"\1 por \2", text)
    text = re.sub(r"(\d)\s?-\s?(\d)", r"\1 a \2", text)
    text = re.sub(r"(?<![\w-])-(\d)", r"menos \1", text)
    replacements = {"&": " y ", "+": " más ", "=": " igual a ", "@": " arroba ",
                    "→": " ", "≈": " aproximadamente ", "<": " menor que ", ">": " mayor que "}
    for symbol, spoken in replacements.items():
        text = text.replace(symbol, spoken)
    return text


def normalize_numbers(text: str) -> str:
    text = re.sub(r"\b(\d{1,2}):(\d{2})\b", _time, text)
    text = re.sub(r"\b(\d{1,3}(?:[.,]\d{3})+)\b(?![.,]\d)",
                  lambda m: re.sub(r"[.,]", "", m.group(1)), text)
    text = re.sub(r"[$]\s?" + _NUMBER, r"\1 dólares", text)
    text = re.sub(_NUMBER + r"\s?€", r"\1 euros", text)
    text = re.sub(r"€\s?" + _NUMBER, r"\1 euros", text)
    text = re.sub(_NUMBER + r"\s?%", r"\1 por ciento", text)
    text = re.sub(r"\b(\d+)[.,](\d+)\b", _decimal, text)
    text = re.sub(r"\b\d{1,12}\b", lambda m: number_words(int(m.group(0))), text)
    return text


class Pronouncer:
    """Editable dictionary (JSON) of how words must sound, plus numbers as words.

    Keys in ALL CAPS only match capitals; the rest match regardless of case.
    """

    def __init__(self, path: str):
        self.path = path
        self.rules: List[Tuple["re.Pattern", str]] = []
        self.reload()

    def reload(self) -> None:
        entries = dict(DEFAULT_PRONUNCIATIONS)
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as fh:
                    entries.update(json.load(fh))
            except (OSError, ValueError):
                pass
        else:
            folder = os.path.dirname(self.path)
            if folder and os.path.isdir(folder):
                with open(self.path, "w", encoding="utf-8") as fh:
                    json.dump(DEFAULT_PRONUNCIATIONS, fh, ensure_ascii=False, indent=2)
        self.rules = []
        for word in sorted(entries, key=len, reverse=True):
            flags = 0 if word.isupper() else re.IGNORECASE
            left = r"(?<!\w)" if word[0].isalnum() else ""
            right = r"(?!\w)" if word[-1].isalnum() else ""
            self.rules.append((re.compile(left + re.escape(word) + right, flags), entries[word]))

    def apply(self, text: str) -> str:
        text = normalize_symbols(text)
        for pattern, spoken in self.rules:
            text = pattern.sub(spoken, text)
        return normalize_numbers(text)


_MARKDOWN_RE = re.compile(r"[*#_`~>\[\]|]")
_SPACES_RE = re.compile(r"\s+")
# Only Latin letters, digits and Spanish punctuation survive (drops emojis and CJK leaks).
_NON_SPEAKABLE_RE = re.compile(r"[^A-Za-z0-9áéíóúüñÁÉÍÓÚÜÑ\s.,;:!?¡¿'\"()-]")
_SENTENCE_END_RE = re.compile(r"([.!?…;:。！？]+)[\"'»)]*\s|(,)\s")
_ABBREVIATIONS = {"sr", "sra", "srta", "dr", "dra", "ud", "uds", "aprox", "núm", "ee", "uu",
                  "ej", "p", "vs"}
# Words a fragment should never end on: XTTS then adds trailing babble or a long pause.
FUNCTION_WORDS = {
    "de", "del", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "e", "o", "u",
    "a", "al", "en", "con", "sin", "que", "por", "para", "se", "su", "sus", "lo", "le", "les",
    "como", "es", "son", "muy", "más", "mi", "mis", "tu", "sobre", "entre", "hacia", "desde",
}


def safe_cut(text: str, limit: int, minimum: int = 12) -> int:
    """Best index <= limit to cut `text`: a comma first, else a space after a content word.

    Returns -1 when there is no acceptable cut (the caller keeps the text whole).
    """
    comma = text.rfind(", ", minimum, limit)
    if comma > 0:
        return comma + 1
    position = text.rfind(" ", minimum, limit + 1)
    while position > 0:
        previous = text[:position].split(" ")[-1].lower().strip(",.;:")
        if previous and previous not in FUNCTION_WORDS:
            return position
        position = text.rfind(" ", minimum, position)
    return -1


def clean_for_tts(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)  # never read code aloud
    text = re.sub(r"(^|\n)\s*\d{1,2}[.)]\s+", r"\1", text)    # "1. " list numbering
    text = _MARKDOWN_RE.sub("", text)
    text = re.sub(r"(^|\s)[-•]\s+", r"\1", text)
    text = text.replace("。", ". ").replace("，", ", ")
    text = _NON_SPEAKABLE_RE.sub("", text)
    return _SPACES_RE.sub(" ", text).strip()


def split_long(text: str, limit: int = 120) -> List[str]:
    """Split a sentence above `limit` characters at commas, then at spaces."""
    if len(text) <= limit:
        return [text]
    parts: List[str] = []
    current = ""
    for piece in re.split(r"(?<=,)\s+", text):
        while len(piece) > limit:
            # Leave at least ~15 characters for the next fragment: XTTS garbles very
            # short fragments ("millón" alone came out as "mijón").
            cut = safe_cut(piece, min(limit, len(piece) - 15))
            if cut <= 0:
                cut = piece.rfind(" ", 0, limit)  # never inside a word
            if cut <= 0:
                break
            parts.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if current and len(current) + len(piece) + 1 > limit:
            parts.append(current)
            current = piece
        else:
            current = f"{current} {piece}".strip()
    if current:
        parts.append(current)
    return parts


class SentenceSplitter:
    """Accumulate streamed tokens and emit sentences (or long comma phrases) when they close."""

    def __init__(self, min_chars: int = 10, soft_split_chars: int = 40, max_chars: int = 120):
        self.buffer = ""
        self.min_chars = min_chars
        self.soft_split_chars = soft_split_chars
        self.max_chars = max_chars

    def feed(self, token: str) -> Iterator[str]:
        self.buffer += token
        start = 0
        for match in _SENTENCE_END_RE.finditer(self.buffer):
            end = match.end()
            candidate = self.buffer[start:end].strip()
            if match.group(2) and len(candidate) < self.soft_split_chars:
                continue
            last_word = candidate.rstrip(".!?…;:\"'»)").split(" ")[-1].lower()
            if len(candidate) < self.min_chars or last_word in _ABBREVIATIONS:
                continue
            yield candidate
            start = end
        self.buffer = self.buffer[start:]
        if len(self.buffer) > self.max_chars:  # Long sentence without punctuation.
            cut = safe_cut(self.buffer, self.max_chars)
            if cut <= 0:
                cut = self.buffer.rfind(" ", 0, self.max_chars)
            if cut > 0:  # Never cut inside a word; keep the rest for the next fragment.
                yield self.buffer[:cut].strip()
                self.buffer = self.buffer[cut:].lstrip()

    def flush(self) -> Iterator[str]:
        rest = self.buffer.strip()
        self.buffer = ""
        if rest:
            yield rest
