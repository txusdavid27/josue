"""Deterministic local clock: Spanish date/time words for prompts and answers.

The language model has no clock. Time and date questions are answered here,
from the operating system, instead of letting the model guess.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Optional

_UNITS = [
    "cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
    "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
    "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós", "veintitrés",
    "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve",
]
_TENS = {3: "treinta", 4: "cuarenta", 5: "cincuenta", 6: "sesenta",
         7: "setenta", 8: "ochenta", 9: "noventa"}
_HUNDREDS = {1: "ciento", 2: "doscientos", 3: "trescientos", 4: "cuatrocientos",
             5: "quinientos", 6: "seiscientos", 7: "setecientos", 8: "ochocientos",
             9: "novecientos"}
WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre"]


def _apocope(words: str) -> str:
    """'uno' becomes 'un' before 'mil' or 'millones' (veintiún mil, treinta y un mil)."""
    if words.endswith("veintiuno"):
        return words[:-len("veintiuno")] + "veintiún"
    if words.endswith("uno"):
        return words[:-3] + "un"
    return words


def number_words(n: int) -> str:
    """Spanish words for an integer, e.g. 2026 -> 'dos mil veintiséis'."""
    if n < 0:
        return "menos " + number_words(-n)
    if n < 30:
        return _UNITS[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        return _TENS[tens] + (" y " + _UNITS[unit] if unit else "")
    if n == 100:
        return "cien"
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        return _HUNDREDS[hundreds] + (" " + number_words(rest) if rest else "")
    if n < 1_000_000:
        thousands, rest = divmod(n, 1000)
        head = "mil" if thousands == 1 else _apocope(number_words(thousands)) + " mil"
        return head + (" " + number_words(rest) if rest else "")
    if n < 1_000_000_000_000:
        millions, rest = divmod(n, 1_000_000)
        head = "un millón" if millions == 1 else _apocope(number_words(millions)) + " millones"
        return head + (" " + number_words(rest) if rest else "")
    return str(n)


def spoken_time(now: datetime) -> str:
    """'Son las tres y cuarto de la tarde' style phrase."""
    hour, minute = now.hour, now.minute
    h12 = hour % 12 or 12
    hour_words = "una" if h12 == 1 else number_words(h12)
    prefix = "Es la" if h12 == 1 else "Son las"
    if minute == 0:
        minutes = " en punto"
    elif minute == 15:
        minutes = " y cuarto"
    elif minute == 30:
        minutes = " y media"
    else:
        minutes = " y " + number_words(minute)
    if hour < 6:
        period = "de la madrugada"
    elif hour < 12:
        period = "de la mañana"
    elif hour < 20:
        period = "de la tarde"
    else:
        period = "de la noche"
    return f"{prefix} {hour_words}{minutes} {period}"


def spoken_date(now: datetime) -> str:
    """'martes veintiocho de octubre de dos mil veintiséis'."""
    day = "primero" if now.day == 1 else number_words(now.day)
    return (f"{WEEKDAYS[now.weekday()]} {day} de {MONTHS[now.month - 1]} "
            f"de {number_words(now.year)}")


def prompt_context(now: datetime) -> str:
    """Compact, unambiguous date/time for the system prompt."""
    return (f"{WEEKDAYS[now.weekday()]} {now.day} de {MONTHS[now.month - 1]} de {now.year}, "
            f"{now.hour:02d}:{now.minute:02d} (hora local)")


def normalize(text: str) -> str:
    """Lowercase, no accents, no punctuation, single spaces."""
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


_POLITE = r"(?:(?:me )?(?:puedes|podrias) decir(?:me)? |dime |sabes |oye |por favor |tony |toni )*"
_TAIL = r"(?: (?:ahora|ahorita|hoy|por favor|senor))*"
_TIME_RE = re.compile(_POLITE + r"(?:que hora es|que horas son|la hora)" + _TAIL)
_DATE_RE = re.compile(
    _POLITE
    + r"(?:que dia es|que fecha es|en que fecha estamos|que dia estamos|a que estamos"
    r"|la fecha|que dia es hoy|que fecha es hoy)"
    + _TAIL
)


def clock_answer(question: str, now: Optional[datetime] = None) -> Optional[str]:
    """Answer plain time/date questions locally. Returns None for anything else.

    Only whole questions match, so "¿a qué hora es mi reunión?" goes to the model.
    """
    now = now or datetime.now()
    text = normalize(question)
    if _TIME_RE.fullmatch(text):
        return f"{spoken_time(now)}."
    if _DATE_RE.fullmatch(text):
        return f"Hoy es {spoken_date(now)}."
    return None
