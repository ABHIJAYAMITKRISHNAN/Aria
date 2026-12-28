import re
from typing import AsyncIterator

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# Sentence end: . ! ? or Devanagari danda, followed by whitespace.
_BOUNDARY = re.compile(r"[.!?।]+[\"')\]]*\s")
_MARKDOWN = re.compile(r"[*_#`>|~]+|^\s*[-•]\s+", re.MULTILINE)

MIN_CHUNK_CHARS = 6
SOFT_SPLIT_CHARS = 140  # split long run-on sentences at a comma


# Common Hindi words written in Latin script (romanised Hinglish).
_ROMAN_HINDI = re.compile(
    r"\b(mera|meri|mere|mujhe|aap|aapka|aapki|kya|kab|kahan|kaise|kyun|hai|hain|nahi|nahin|"
    r"haan|chahiye|karna|karo|kijiye|batao|bataiye|abhi|kitna|kitne|wala|wali|bhai|ji)\b",
    re.IGNORECASE,
)


def has_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI.search(text))


def is_hindi_or_hinglish(text: str) -> bool:
    """Devanagari, or at least two common romanised Hindi words."""
    return has_devanagari(text) or len(_ROMAN_HINDI.findall(text)) >= 2


def clean_for_speech(text: str) -> str:
    return re.sub(r"\s+", " ", _MARKDOWN.sub("", text)).strip()


async def sentence_chunks(tokens: AsyncIterator[str]) -> AsyncIterator[str]:
    """Group a token stream into speakable sentence-sized chunks."""
    buf = ""
    async for tok in tokens:
        buf += tok
        while True:
            cut = None
            for m in _BOUNDARY.finditer(buf):
                if len(buf[: m.end()].strip()) >= MIN_CHUNK_CHARS:
                    cut = m.end()
                    break
            if cut is None and len(buf) > SOFT_SPLIT_CHARS:
                comma = buf.rfind(", ", 0, SOFT_SPLIT_CHARS)
                if comma > MIN_CHUNK_CHARS:
                    cut = comma + 2
            if cut is None:
                break
            chunk = clean_for_speech(buf[:cut])
            buf = buf[cut:]
            if chunk:
                yield chunk
    tail = clean_for_speech(buf)
    if tail:
        yield tail
