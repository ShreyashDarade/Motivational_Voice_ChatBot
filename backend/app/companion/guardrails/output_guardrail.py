"""Watch what the companion says for its own instructions."""
import re

from app.companion.guardrails.text_normaliser import normalise
from app.companion.prompts import companion_prompt as prompt

RUN = 7  # words in a row
ALLOWED = 1  # one shared run can be chance; two is a quotation


def _runs(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", normalise(text))
    return {tuple(words[i:i + RUN]) for i in range(len(words) - RUN + 1)}


# The safety section is left out: repeating its words to someone at risk is exactly what we want.
_PRIVATE = _runs(" ".join(text for name, text in prompt.SECTIONS.items() if name != "safety"))


def offers_help(text: str) -> bool:
    """The companion names the help link when it senses risk, so its own words are a third signal."""
    return "get help now" in normalise(text)


def leaks(text: str) -> bool:
    return prompt.CANARY in text.casefold() or len(_runs(text) & _PRIVATE) > ALLOWED
