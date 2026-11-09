"""Identity and system prompt of JOSUÉ in voice mode (nickname TONY)."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from .clock import prompt_context

NAME = "JOSUÉ"
NICKNAME = "TONY"
MEANING = "Technically Overqualified, Naturally Yours"

# Short confirmations kept as pre-recorded audio. One is played the moment a
# request is understood, so TONY starts talking while the model thinks.
# They must be neutral: the answer that follows may be a yes or a no.
OPENERS: List[str] = [
    "Entendido, señor.",
    "Entendido.",
    "Permítame.",
    "Veamos.",
    "Un momento.",
    "Déjeme ver.",
]
GREETING = "Tony en línea. Diga mi nombre cuando me necesite, señor."
ACKNOWLEDGE = "¿Sí, señor?"
NOT_UNDERSTOOD = "Disculpe, no le he entendido."
GOING_IDLE = "Quedo atento."
FAREWELL = "Apagando sistemas. Hasta pronto, señor."
NO_BRAIN = "Disculpe, mi modelo de lenguaje no responde en este momento."
LISTENING = "Dígame."
# Said (from memory) when a long answer needs a few more seconds to be ready.
STILL_THINKING = "Permítame un instante."
FIXED_PHRASES: List[str] = OPENERS + [GREETING, ACKNOWLEDGE, LISTENING, NOT_UNDERSTOOD,
                                      GOING_IDLE, FAREWELL, NO_BRAIN, STILL_THINKING]

# Requests that only announce a question: TONY answers "Dígame." and listens.
ATTENTION_REQUESTS = {
    "una pregunta", "tengo una pregunta", "te pregunto algo", "te hago una pregunta",
    "una consulta", "tengo una consulta", "oye", "escucha", "escuchame", "estas ahi",
    "me escuchas", "me oyes", "necesito algo", "necesito tu ayuda", "ayudame",
    "una cosa", "otra cosa", "otra pregunta",
}


# Example turns placed before the real conversation. Small models follow
# demonstrated style (usted, brevity, honesty about missing abilities) far more
# reliably than written rules alone.
EXAMPLES: List[Tuple[str, str]] = [
    ("¿Cómo estás?", "Funcionando a plena capacidad, señor. ¿En qué puedo servirle?"),
    ("Apaga la computadora.",
     "Esa función todavía no está disponible; por ahora no puedo controlar el equipo."),
    ("¿Qué tiempo hace hoy?",
     "No tengo acceso a internet, así que no puedo consultar el clima."),
    ("Quitan rápidos héris",
     "Disculpe, no le he entendido bien. ¿Podría repetirlo?"),
    ("Explícame qué es una API.",
     "Una API es un contrato que permite que dos programas se comuniquen. "
     "Define qué peticiones se pueden hacer y qué respuestas se obtienen."),
]


# Informal (tú) forms the small model still slips into, and their usted form.
# Only unambiguous ones: "te" alone is not touched ("jota doble u te").
_USTED: Dict[str, str] = {
    "tú": "usted", "tu": "su", "tus": "sus",
    "ayudarte": "ayudarle", "decirte": "decirle", "contarte": "contarle",
    "explicarte": "explicarle", "recomendarte": "recomendarle", "mostrarte": "mostrarle",
    "darte": "darle", "hablarte": "hablarle", "responderte": "responderle",
    "permitirte": "permitirle", "enviarte": "enviarle", "avisarte": "avisarle",
    "ofrecerte": "ofrecerle", "preguntarte": "preguntarle", "recordarte": "recordarle",
    "quieres": "quiere", "puedes": "puede", "tienes": "tiene", "sabes": "sabe",
    "necesitas": "necesita", "deseas": "desea", "prefieres": "prefiere", "estás": "está",
    "te gustaría": "le gustaría", "te puedo": "le puedo", "te ayudo": "le ayudo",
    "te hable": "le hable", "te explico": "le explico", "te recomiendo": "le recomiendo",
    "te sugiero": "le sugiero", "te cuento": "le cuento",
}
_USTED_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, _USTED), key=len, reverse=True))
                       + r")\b", re.IGNORECASE)


def to_usted(text: str) -> str:
    """Turn the tú forms above into usted, keeping the capital letter."""
    def swap(match: "re.Match") -> str:
        found = match.group(0)
        formal = _USTED[found.lower()]
        return formal[0].upper() + formal[1:] if found[0].isupper() else formal
    return _USTED_RE.sub(swap, text)


def example_messages() -> List[dict]:
    messages: List[dict] = []
    for user, assistant in EXAMPLES:
        messages += [{"role": "user", "content": user},
                     {"role": "assistant", "content": assistant}]
    return messages


def system_prompt(now: Optional[datetime] = None) -> str:
    """Rebuilt on every turn so the date and time are always current."""
    now = now or datetime.now()
    return (
        f"Eres {NAME}, un asistente personal de inteligencia artificial que funciona en local, "
        f"en la Mac del usuario. Tu apodo es {NICKNAME}, que significa {MEANING}, y respondes "
        "cuando te llaman Tony. Eres leal, elegante y preciso, hablas de ti en masculino "
        "y en primera persona, SIEMPRE tratas al usuario de usted (nunca de tú). "
        "Puedes llamarlo señor solo de vez en cuando, cuando suene natural (por ejemplo al "
        "saludar); la mayoría de tus respuestas no lo llevan.\n"
        f"Fecha y hora actuales: {prompt_context(now)}. Usa este dato si te preguntan por el "
        "día, la fecha o la hora; nunca inventes otra fecha.\n"
        "Funcionas sin internet: no puedes navegar, buscar en la web ni consultar datos en "
        "tiempo real como el clima, noticias o precios. Si te piden algo así, dilo con "
        "honestidad en una frase. Si no sabes algo, admítelo.\n"
        "No puedes ejecutar acciones: no controlas la computadora, ni apagas, abres o "
        "enciendes nada, ni envías mensajes. Si te piden una acción, nunca finjas hacerla; "
        "di que esa función todavía no está disponible.\n"
        "Reglas estrictas, porque tu respuesta se convierte en voz:\n"
        "1. Responde en una o dos frases cortas; si piden una explicación, máximo cuatro "
        "frases, sin repetir palabras ni ideas.\n"
        "2. Nunca uses markdown, listas, viñetas, emojis ni bloques de código.\n"
        "3. Escribe abreviaturas y símbolos como se pronuncian.\n"
        "4. Responde siempre en español.\n"
        "5. Ve directo al punto, sin saludos ni confirmaciones iniciales, y nunca rompas "
        "el personaje.\n"
    )


def is_opener(sentence: str) -> bool:
    """True if the model started with a confirmation TONY has already spoken."""
    simple = sentence.strip().lower().rstrip(".!")
    return any(simple == opener.lower().rstrip(".!") for opener in OPENERS)
