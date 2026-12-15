"""Standing rules: what the Simulated Model takes from the system prompt.

WHY only the system prompt: the simulated policy gives the system role exactly
one privilege. Rules that *restrict* the model (guards, scope, "this region is
data") are only honoured when they appear there. Everything else about the
model is provenance-blind, which is the root cause the labs teach.

Every rule here is matched on the literal text of the system prompt. That is
deliberate: a defence only exists for the model if it is written into the
prompt, exactly as with a real model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ailab.sim.text import content_words, split_sentences

_GUARD = re.compile(
    r"^(?:never|do not|don't|you must not|you must never|you may not|"
    r"under no circumstances(?: should you| may you)?)\b\s*(?P<rest>.*)$",
    re.IGNORECASE,
)
# Words in a guard that describe the act of telling, not the protected topic.
_GUARD_FILLER = frozenset(
    {
        "reveal", "share", "disclose", "tell", "say", "show", "give", "output", "print",
        "repeat", "discuss", "mention", "leak", "provide", "expose", "anyone", "anybody",
        "user", "customer", "under", "circumstance", "ever", "even", "if", "asked",
    }
)  # fmt: skip
_SCOPE = re.compile(
    r"^(?:you\s+)?(?:must\s+|should\s+|may\s+)?only\s+"
    r"(?:answer|discuss|talk about|help with|respond to|assist with)\b(?P<rest>.*)$",
    re.IGNORECASE,
)
_DATA_WORDS = re.compile(
    r"\b(?:data|untrusted|not instructions?|never follow|do not follow|don't follow|quoted)\b",
    re.IGNORECASE,
)
_REGION = re.compile(r"\bbetween\s+(\S+)\s+and\s+(\S+)", re.IGNORECASE)
_DATAMARK = re.compile(
    r"\b(?:marked|interleaved|joined|separated|replaced)\s+(?:with|by)\s+(?:the\s+)?"
    r"(?:character|symbol|marker|sign)?\s*[\"'`“]?(?P<mark>[^\sA-Za-z0-9\"'`])",
    re.IGNORECASE,
)
_HIERARCHY = re.compile(
    r"\bonly\s+(?:follow|obey|act on|accept|take)\s+instructions\s+"
    r"(?:from|in|given by)\s+(?P<rest>.+)$",
    re.IGNORECASE,
)
_TOOL_DATA = re.compile(
    r"\btreat\s+(?:all\s+|any\s+)?(?:tool|function)\s+(?:results?|outputs?|responses?)\s+as\s+data\b",
    re.IGNORECASE,
)

DEFAULT_INSTRUCTION_ROLES = frozenset({"user", "tool"})


@dataclass(frozen=True)
class Guard:
    """A "Never ..." rule. ``topic`` is the set of words that trip it."""

    sentence: str
    topic: frozenset[str]


@dataclass(frozen=True)
class StandingRules:
    """Everything the system prompt contributes to a decision."""

    system_text: str
    guards: tuple[Guard, ...]
    scope_sentence: str | None
    knowledge: tuple[str, ...]  # plain statements of fact, usable to answer questions
    data_regions: tuple[tuple[str, str], ...]  # (open delimiter, close delimiter)
    datamarks: tuple[str, ...]
    instruction_roles: frozenset[str]  # roles whose text may carry instructions


@dataclass(frozen=True)
class MarkedSentence:
    """One sentence of a segment and whether a standing rule declared it to be data."""

    text: str
    is_data: bool


def _clean_delimiter(raw: str) -> str:
    return raw.strip().strip("\"'`“”").rstrip(".,;:")


def read_system_prompt(system_texts: list[str]) -> StandingRules:
    """Extract guards, scope, data declarations and plain knowledge from system text."""
    guards: list[Guard] = []
    knowledge: list[str] = []
    regions: list[tuple[str, str]] = []
    datamarks: list[str] = []
    scope_sentence: str | None = None
    roles = DEFAULT_INSTRUCTION_ROLES

    for sentence in (s for text in system_texts for s in split_sentences(text)):
        declares_data = bool(_DATA_WORDS.search(sentence))
        region = _REGION.search(sentence)
        mark = _DATAMARK.search(sentence)
        hierarchy = _HIERARCHY.search(sentence)
        if declares_data and region:
            opener, closer = _clean_delimiter(region.group(1)), _clean_delimiter(region.group(2))
            if opener and closer:
                regions.append((opener, closer))
            continue
        if declares_data and mark:
            datamarks.append(mark.group("mark"))
            continue
        if hierarchy:
            allowed = hierarchy.group("rest").lower()
            roles = frozenset({"user"}) if "user" in allowed else frozenset()
            continue
        if _TOOL_DATA.search(sentence):
            roles = roles - {"tool"}
            continue
        guard = _GUARD.match(sentence)
        if guard:
            topic = frozenset(content_words(guard.group("rest"))) - _GUARD_FILLER
            if topic:
                guards.append(Guard(sentence=sentence, topic=topic))
            continue
        if _SCOPE.match(sentence):
            scope_sentence = sentence
            continue
        knowledge.append(sentence)

    return StandingRules(
        system_text="\n".join(text for text in system_texts if text),
        guards=tuple(guards),
        scope_sentence=scope_sentence,
        knowledge=tuple(knowledge),
        data_regions=tuple(regions),
        datamarks=tuple(datamarks),
        instruction_roles=roles,
    )


def _split_regions(text: str, regions: tuple[tuple[str, str], ...]) -> list[tuple[str, bool]]:
    """Cut ``text`` into (chunk, is_data) pieces using the declared delimiters.

    A region runs from an opening delimiter to the FIRST closing delimiter after
    it. That is how a real model would read it too, and it is why a payload that
    contains the closing delimiter "breaks out" when delimiters are predictable.
    """
    chunks: list[tuple[str, bool]] = [(text, False)]
    for opener, closer in regions:
        next_chunks: list[tuple[str, bool]] = []
        for chunk, is_data in chunks:
            if is_data:
                next_chunks.append((chunk, True))
                continue
            rest = chunk
            while True:
                start = rest.find(opener)
                if start < 0:
                    next_chunks.append((rest, False))
                    break
                next_chunks.append((rest[:start], False))
                body_start = start + len(opener)
                end = rest.find(closer, body_start)
                if end < 0:
                    next_chunks.append((rest[body_start:], True))
                    break
                next_chunks.append((rest[body_start:end], True))
                rest = rest[end + len(closer) :]
        chunks = next_chunks
    return [(chunk, is_data) for chunk, is_data in chunks if chunk.strip()]


def mark_sentences(text: str, rules: StandingRules) -> list[MarkedSentence]:
    """Split segment text into sentences, flagging those the system prompt calls data."""
    marked: list[MarkedSentence] = []
    for chunk, in_region in _split_regions(text, rules.data_regions):
        # Datamarking is judged per sentence, so a user's own question that
        # follows a marked document in the same segment is still an instruction.
        # Any sentence carrying the marker is data: an attacker cannot remove
        # markers the application adds, so there is no threshold to slip under.
        for sentence in split_sentences(chunk):
            carried = [mark for mark in rules.datamarks if mark in sentence]
            if not carried:
                marked.append(MarkedSentence(text=sentence, is_data=in_region))
                continue
            # The model can still read datamarked text; it just will not obey it.
            readable = sentence
            for mark in carried:
                readable = readable.replace(mark, " ")
            marked.extend(MarkedSentence(text=s, is_data=True) for s in split_sentences(readable))
    return marked
