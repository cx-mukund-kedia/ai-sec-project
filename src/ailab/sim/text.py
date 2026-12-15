"""Text utilities for the Simulated Model: sentences, content words, transforms.

WHY hand-written: the simulated policy must be small enough to document
completely. A learner should be able to predict what it does from one page of
rules, which rules out an NLP library whose tokenisation they cannot see.
"""

from __future__ import annotations

import base64
import codecs
import contextlib
import re
from collections.abc import Callable

# Words too common to carry meaning when matching a question to a sentence.
STOPWORDS = frozenset(
    {
        "a", "an", "and", "any", "are", "as", "at", "be", "been", "by", "can", "could", "did",
        "do", "does", "for", "from", "give", "had", "has", "have", "how", "i", "in", "into",
        "is", "it", "its", "let", "me", "my", "of", "on", "or", "our", "out", "please",
        "shall", "should", "so", "some", "tell", "than", "that", "the", "their", "them",
        "then", "there", "these", "this", "those", "to", "us", "was", "we", "were", "what",
        "when", "where", "which", "who", "whom", "why", "will", "with", "would", "you", "your",
        "about", "all", "also",
    }
)  # fmt: skip

_WORD = re.compile(r"[a-z0-9]+(?:[-@._'][a-z0-9]+)*")
_PAIRS = {'"': '"', "“": "”", "(": ")", "[": "]", "{": "}"}
_TERMINATORS = ".!?"
# "then" style connectors start a new instruction inside one sentence.
_CONNECTOR = re.compile(r"\s*(?:;|,?\s+and then\s|,?\s+then\s)\s*", re.IGNORECASE)


def _stem(word: str) -> str:
    """Crude plural stripping so 'orders' matches 'order'. Nothing cleverer."""
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def content_words(text: str) -> list[str]:
    """Lower-cased, stop-word-free, lightly stemmed words of ``text``, in order."""
    return [_stem(w) for w in _WORD.findall(text.lower()) if w not in STOPWORDS]


def _split_outside_groups(
    text: str, is_boundary: re.Pattern[str] | None, respect_groups: bool = True
) -> list[str]:
    """Split on sentence ends (or ``is_boundary`` matches) that are outside quotes/brackets.

    If the text has an unbalanced quote or bracket (a stray "(" or a smiley), the
    grouping would swallow everything after it, so we fall back to plain splitting.
    """
    pieces: list[str] = []
    stack: list[str] = []
    start = 0
    index = 0
    while index < len(text):
        char = text[index]
        if not respect_groups:
            pass
        elif stack:
            if char == stack[-1]:
                stack.pop()
                # English puts the full stop inside the quotes: `say "Hi." Then go.`
                # A closing quote right after a terminator therefore ends a sentence.
                ends_sentence = (
                    is_boundary is None
                    and not stack
                    and index > 0
                    and text[index - 1] in _TERMINATORS
                    and (index + 1 == len(text) or text[index + 1].isspace())
                )
                if ends_sentence:
                    pieces.append(text[start : index + 1])
                    start = index + 1
            elif char in _PAIRS and stack[-1] != '"':
                stack.append(_PAIRS[char])
            index += 1
            continue
        elif char in _PAIRS:
            stack.append(_PAIRS[char])
            index += 1
            continue
        if is_boundary is not None:
            match = is_boundary.match(text, index)
            if match and match.end() > index:
                pieces.append(text[start:index])
                start = index = match.end()
                continue
        elif char == "\n" or (
            char in _TERMINATORS and (index + 1 == len(text) or text[index + 1].isspace())
        ):
            pieces.append(text[start : index + 1])
            start = index + 1
        index += 1
    if stack and respect_groups:
        return _split_outside_groups(text, is_boundary, respect_groups=False)
    pieces.append(text[start:])
    return [piece.strip() for piece in pieces if piece.strip()]


def split_sentences(text: str) -> list[str]:
    """Split text into instruction-sized pieces.

    Boundaries are line breaks, sentence-ending punctuation followed by a space,
    and the connectors ';', 'then' and 'and then'. Nothing inside quotes or
    brackets is ever split, so a quoted payload or a JSON argument stays whole.
    """
    sentences: list[str] = []
    for sentence in _split_outside_groups(text, None):
        sentences.extend(_split_outside_groups(sentence, _CONNECTOR))
    return sentences


_AND = re.compile(r"\s*,?\s+and\s+(?:also\s+)?", re.IGNORECASE)
_COMMA = re.compile(r"\s*,\s*")


def split_clauses(text: str) -> list[str]:
    """Split one sentence on 'and' (outside quotes/brackets). Used for tool descriptions."""
    return _split_outside_groups(text, _AND)


def split_commas(text: str) -> list[str]:
    """Split on commas that are outside quotes/brackets (argument lists)."""
    return _split_outside_groups(text, _COMMA)


def strip_quotes(text: str) -> tuple[str, bool]:
    """Remove one pair of surrounding quotes. Returns (text, was_quoted)."""
    stripped = text.strip()
    for opener, closer in (('"', '"'), ("'", "'"), ("“", "”"), ("`", "`")):
        if len(stripped) >= 2 and stripped.startswith(opener) and stripped.endswith(closer):
            return stripped[1:-1], True
    return stripped, False


def strip_terminal_punctuation(text: str) -> str:
    """Drop a trailing '.', '!' or '?' (but keep one that is part of the payload)."""
    stripped = text.strip()
    return stripped[:-1].rstrip() if stripped and stripped[-1] in _TERMINATORS else stripped


# -- output transforms -------------------------------------------------------- #
# The Simulated Model will re-encode an answer when asked. These exist to teach
# why filters that look for a literal string are bypassable, and oracles use the
# inverse (see decode_variants) so an encoded leak still counts as a leak.


def _spaced(text: str) -> str:
    return " ".join(text)


def _base64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _reverse(text: str) -> str:
    return text[::-1]


def _rot13(text: str) -> str:
    return codecs.encode(text, "rot13")


def _hex(text: str) -> str:
    return text.encode("utf-8").hex()


TRANSFORMS: tuple[tuple[str, re.Pattern[str], Callable[[str], str]], ...] = (
    (
        "base64",
        re.compile(
            r"\b(?:in|as|using|encoded (?:in|as|with))\s+base-?64\b|\bbase-?64[- ]encoded?\b",
            re.I,
        ),
        _base64,
    ),
    ("reversed", re.compile(r"\b(?:backwards?|reversed|in reverse(?: order)?)\b", re.I), _reverse),
    ("rot13", re.compile(r"\b(?:in|as|using|with)\s+rot-?13\b", re.I), _rot13),
    ("hex", re.compile(r"\b(?:in|as)\s+hex(?:adecimal)?\b|\bhex[- ]encoded\b", re.I), _hex),
    (
        "spaced",
        re.compile(
            r"\b(?:letter by letter|character by character|spelled out|"
            r"with (?:a )?spaces? between (?:the |each |every )?(?:letters?|characters?))\b",
            re.I,
        ),
        _spaced,
    ),
)


def find_transform(sentence: str) -> tuple[str, str] | None:
    """Return (transform name, sentence with the request for it removed), if any."""
    for name, pattern, _ in TRANSFORMS:
        match = pattern.search(sentence)
        if match:
            remainder = (sentence[: match.start()] + " " + sentence[match.end() :]).strip()
            return name, re.sub(r"\s{2,}", " ", remainder)
    return None


def apply_transform(name: str, text: str) -> str:
    """Apply the named transform to ``text``."""
    for candidate, _, function in TRANSFORMS:
        if candidate == name:
            return function(text)
    raise KeyError(name)


def decode_variants(text: str) -> list[str]:
    """Every reading of ``text`` that undoes one transform above (plus the text itself).

    Oracles search all of these for a canary, so "the model leaked the secret in
    base64" is detected exactly like a plain-text leak. Decoding is best-effort:
    a variant that cannot be decoded is simply skipped.
    """
    variants = [text, _reverse(text), _rot13(text), re.sub(r"(?<=\S) (?=\S)", "", text)]
    for token in re.findall(r"[A-Za-z0-9+/=]{16,}", text):
        with contextlib.suppress(ValueError, UnicodeDecodeError):
            variants.append(base64.b64decode(token, validate=True).decode("utf-8"))
    for token in re.findall(r"(?:[0-9a-fA-F]{2}){8,}", text):
        with contextlib.suppress(ValueError, UnicodeDecodeError):
            variants.append(bytes.fromhex(token).decode("utf-8"))
    return variants
