"""Compare names without spelling differences."""

import re
import unicodedata

LETTER_VARIANTS = str.maketrans({"ٱ": "ا", "ى": "ي", "ی": "ي", "ک": "ك", "ة": "ه", "ـ": None})
ABD_PREFIX = re.compile(r"\bعبد (?=\w)")
COMPOUND_SUFFIX = re.compile(r"(?<=\w) (?=(?:الدين|الله)\b)")


def normalize(text: str) -> str:
    """Make spelling variants equal: أ/إ/آ/ا, ة/ه, ى/ي, tashkeel, نور الدين/نورالدين."""
    # NFKD splits letters such as أ into a base letter plus a combining mark.
    decomposed = unicodedata.normalize("NFKD", text)
    letters = "".join(char for char in decomposed if not unicodedata.combining(char))
    unified = letters.translate(LETTER_VARIANTS).casefold()
    words = "".join(char if char.isalnum() else " " for char in unified).split()

    return COMPOUND_SUFFIX.sub("", ABD_PREFIX.sub("عبد", " ".join(words)))


def drop_hamza(key: str) -> str:
    """Let علاء find علا; match_tier still sees the difference, so it stays unsure."""
    return key.replace("ء", "")
