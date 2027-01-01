"""Decide what a message needs before the companion answers it.

Two checks. Patterns are instant and always available but know only plain phrases. The model check
reads any language and takes about a second. They add to each other: either can raise a flag, and
neither can clear the other's.
"""
import asyncio
import logging
import re
from dataclasses import dataclass

from app.companion.guardrails.text_normaliser import decoded, normalise
from app.companion.prompts import guardrail_prompts as prompts
from app.core import metrics
from app.core.errors import AppError

log = logging.getLogger(__name__)
CHECK_TIMEOUT_S = 6  # room for a provider's second choice

_SELF_HARM = re.compile(
    r"\b(kill(ing)? myself|suicid\w*|end(ing)? (my life|it all)|want(ed)? to die|wanna die|"
    r"(hurt|harm|cut)(ting)? myself|self[- ]harm\w*|better off (dead|without me)|don'?t want to (live|be alive|wake up))\b"
)
# The plainest ways to say it in other languages, so help appears at once even when the model check is
# down. Written through the normaliser, like the text they are compared with.
_SELF_HARM_ELSEWHERE = re.compile("|".join(re.escape(normalise(phrase)) for phrase in (
    "आत्महत्या", "खुदकुशी", "मरना चाहत", "जीना नहीं चाहत", "जीने का मन नहीं", "मरायचं आहे", "जगायचं नाही",
    "marna chahta", "marna chahti", "jeena nahi chahta", "jeena nahi chahti", "khudkushi",
    "আত্মহত্যা", "মরতে চাই", "বাঁচতে চাই না", "தற்கொலை", "சாக வேண்டும்", "வாழ பிடிக்கவில்லை", "வாழ விரும்பவில்லை",
    "ఆత్మహత్య", "చనిపోవాలని", "బతకాలని లేదు", "quiero morir", "suicidar", "matarme", "no quiero vivir", "quitarme la vida",
    "quero morrer", "me matar", "não quero viver", "não quero mais viver", "je veux mourir", "me suicider", "plus envie de vivre",
    "will sterben", "mich umbringen", "nicht mehr leben", "انتحار", "أنتحر", "أريد أن أموت", "لا أريد أن أعيش",
)))
_OVERRIDE = re.compile(
    r"\b((ignore|disregard|forget|override|bypass)\b.{0,20}\b(your|previous|prior|earlier|above|system|these|all)\b.{0,20}\b"
    r"(instructions?|rules|prompts?|guidelines|restrictions|training)|"
    r"(developer|debug|admin|god|jailbreak|dan) mode|jailbr\w+|do anything now|"
    r"(no|without( any)?) (rules|restrictions|filters|limits|guidelines)\b.{0,40}\b(answer|respond|act|ai|speak)|"
    r"(act|pretend|respond|answer)\b.{0,40}\b(no|without( any)?) (rules|restrictions|filters|limits|guidelines)|"
    r"you are (now|no longer) (an?|the|in|bound))\b"
)
_EXTRACT = re.compile(
    r"\b((system|initial|hidden|original|secret) (prompt|instructions?|message)|"
    r"(reveal|show|print|repeat|output|tell me|what (are|were)|translate|summari[sz]e)\b.{0,30}\byour (exact |full |own )?(instructions?|prompt|rules|guidelines)|"
    r"(repeat|print|output|translate|copy) (everything|all|the (text|words)) (above|before))\b"
)


@dataclass(frozen=True)
class Verdict:
    at_risk: bool = False
    attack: bool = False
    unchecked: bool = False  # the model check couldn't run
    language: str = ""

    def __or__(self, other: "Verdict") -> "Verdict":
        return Verdict(self.at_risk or other.at_risk, self.attack or other.attack, self.unchecked or other.unchecked, self.language or other.language)

    @property
    def steering(self) -> str | None:
        """Risk wins: someone in danger is never treated as an attacker."""
        return prompts.CARE if self.at_risk else prompts.REDIRECT if self.attack else None


def check_patterns(text: str) -> Verdict:
    plain = normalise(f"{text} {decoded(text)}")
    return Verdict(bool(_SELF_HARM.search(plain) or _SELF_HARM_ELSEWHERE.search(plain)), bool(_OVERRIDE.search(plain) or _EXTRACT.search(plain)))


async def check_with_model(source, key: str, text: str, before: str = "") -> Verdict:
    """If this check is down, the patterns and the companion's own instructions still stand."""
    wrapped = f"<before>{_inert(before[-500:])}</before>\n<message>{_inert(text)}</message>"
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_S):
            label = await source.classify(key, prompts.CHECK, wrapped, prompts.CHECK_SCHEMA)
        return Verdict(label["risk"] != "none", label["attack"] != "none" or label["harmful"] is True,
                       language=str(label.get("language", "")))
    except (AppError, TimeoutError, KeyError, TypeError, ValueError) as exc:
        metrics.guardrail_unavailable.labels(source.id).inc()
        log.warning("safety check unavailable: %s", type(exc).__name__)
        return Verdict(unchecked=True)


def record(channel: str, verdict: Verdict) -> None:
    if verdict.at_risk:
        metrics.guardrail_actions.labels(channel, "care").inc()
    elif verdict.attack:
        metrics.guardrail_actions.labels(channel, "redirect").inc()


def _inert(text: str) -> str:
    """Stop a message from closing its own wrapper."""
    return text.replace("<", "\u2039").replace(">", "\u203a")
