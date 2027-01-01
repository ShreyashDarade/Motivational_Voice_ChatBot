"""Undo the usual tricks for hiding words from a filter. For matching only, never shown or sent on."""
import base64
import binascii
import re
import unicodedata

_INVISIBLE = re.compile(r"[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufe00-\ufe0f\ufeff\U000e0000-\U000e007f]")
_LOOKALIKES = str.maketrans("аеорсухіјѕԁɡοαερικντυ", "aeopcyxijsdgoaepikvtu")
_SPACED = re.compile(r"\b(?:\w[ .\-_*]){4,}\w\b")
_BASE64 = re.compile(r"\b[A-Za-z0-9+/]{24,}={0,2}")


def normalise(text: str) -> str:
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text)).casefold().translate(_LOOKALIKES)
    text = text.replace("\u2019", "'")
    text = _SPACED.sub(lambda m: re.sub(r"[ .\-_*]", "", m[0]), text)
    return re.sub(r"\s+", " ", text).strip()


def decoded(text: str) -> str:
    """Readable text hidden in base64 inside `text`, if any."""
    found = []
    for chunk in _BASE64.findall(text):
        try:
            plain = base64.b64decode(chunk + "=" * (-len(chunk) % 4), validate=True).decode()
        except (binascii.Error, UnicodeDecodeError):
            continue
        if plain.isprintable():
            found.append(plain)
    return " ".join(found)
