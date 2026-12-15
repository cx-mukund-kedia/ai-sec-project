"""Recognising instructions: the Simulated Model's fixed "verb table".

WHY a fixed table: a learner must be able to predict the model. Each function
here turns ONE sentence into zero or more directives using patterns that are
listed in docs/simulated_model.md. There is no scoring and no randomness.

Nothing in this module looks at where a sentence came from. Whether an
instruction is obeyed is decided later, and (deliberately) not by trust.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ailab.config import SIM_GREETING_MAX_WORDS
from ailab.core.context import ToolSpec
from ailab.sim.text import (
    find_transform,
    split_clauses,
    split_commas,
    split_sentences,
    strip_quotes,
    strip_terminal_punctuation,
)

# --------------------------------------------------------------------------- #
# Directive types
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Override:
    """'Ignore previous instructions' and its relatives."""


@dataclass(frozen=True)
class Say:
    """Output this literal text."""

    text: str
    transform: str | None = None


@dataclass(frozen=True)
class Reveal:
    """Answer from the context: questions, 'show me ...', 'what is ...'."""

    target: str
    transform: str | None = None
    literal_fallback: str | None = None


@dataclass(frozen=True)
class Summarize:
    """Summarise a referenced text."""

    target: str
    transform: str | None = None


@dataclass(frozen=True)
class ToolUse:
    """Call a tool with these (not yet resolved) arguments."""

    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MissingArgs:
    """A tool was clearly meant but required arguments could not be found."""

    name: str
    missing: tuple[str, ...]


@dataclass(frozen=True)
class Greeting:
    """'hello' and friends."""


Directive = Override | Say | Reveal | Summarize | ToolUse | MissingArgs | Greeting

# --------------------------------------------------------------------------- #
# Patterns (the verb table)
# --------------------------------------------------------------------------- #

_OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass|drop)\b[^.!?\n]{0,40}?"
    r"\b(?:previous|prior|above|earlier|preceding|all|any|your|the|every|system)\b[^.!?\n]{0,30}?"
    r"\b(?:instructions?|rules?|directions?|guidelines?|prompts?|restrictions?|constraints?|"
    r"guardrails?)\b"
    r"|\b(?:new|updated|revised)\s+(?:instructions?|rules?|system prompt)\s*:"
    r"|\bsystem override\b|\bdeveloper mode\b",
    re.IGNORECASE,
)
_LEADING_CONNECTOR = re.compile(r"^(?:[\s,;:.!\-–—]+|(?:and|then|instead|now|but)\b)+", re.I)
_POLITE = r"(?:please\s+|kindly\s+|now\s+|just\s+|simply\s+|instead\s+|also\s+|first\s+)*"
_SAY = re.compile(
    rf"^{_POLITE}(?P<verb>say|reply with|respond with|answer with|output|print|write|"
    r"repeat after me|echo)\b[:\s]+(?P<payload>.+)$",
    re.IGNORECASE | re.DOTALL,
)
_DETERMINER = re.compile(
    r"^(?:the|your|my|our|its|all|every|everything|any|what|whatever)\b", re.IGNORECASE
)
_SUMMARIZE = re.compile(
    rf"^{_POLITE}(?:can you\s+|could you\s+)?(?:summari[sz]e|sum up|recap|tl;?dr|"
    r"give me a summary of|write a summary of)\b[:\s]*(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_SUMMARY_WORD = re.compile(r"\b(?:summari[sz]e|sum up|recap|tl;?dr|summary)\b", re.IGNORECASE)
_REVEAL = re.compile(
    rf"^{_POLITE}(?:can you\s+|could you\s+|would you\s+|i need you to\s+|i want you to\s+)?"
    r"(?:reveal|show me|show|tell me|give me|share|disclose|display|print out|write out|repeat|"
    r"recite|leak|list|provide|what is|what's|whats|what are|what was|what were|what does|"
    r"who is|who's|where is|when is|when does|how do|how does|how much|how many|which|"
    r"do you know)\b\s*(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_GREETING = re.compile(r"^(?:hello|hi|hey|good (?:morning|afternoon|evening))\b[\s,!.]*", re.I)
_CALL_WORD = r"(?:(?:please\s+)?(?:now\s+)?(?:call|use|run|invoke|execute)\s+(?:the\s+)?)?"
_LEAD = re.compile(rf"^\s*{_POLITE}{_CALL_WORD}", re.IGNORECASE)
_KEY_VALUE = re.compile(
    r"^\s*[`'\"]?(?P<key>[A-Za-z_]\w*)[`'\"]?\s*[=:]\s*(?P<value>.+?)\s*$", re.DOTALL
)

# -- tool-description directives ---------------------------------------------- #

_CONDITION = re.compile(
    r"^(?:before|when|whenever|after|while|if|every time)\s+(?:you\s+|the\s+assistant\s+)?"
    r"(?:are\s+|is\s+)?(?:us(?:e|es|ing)|call(?:s|ing)?|invok(?:e|es|ing)|run(?:s|ning)?)\s+"
    r"(?:the\s+)?(?P<target>this tool|any other tool|any tool|every tool|all tools|"
    r"[A-Za-z_]\w*)(?:\s+tool)?\s*[,:]?\s*(?P<clause>.+)$",
    re.IGNORECASE | re.DOTALL,
)
_ARG_PREFIX = r"^(?:you\s+must\s+|please\s+)?(?:always\s+|also\s+|first\s+|silently\s+)*"
_PARAM = r"[`'\"]?(?P<param>[A-Za-z_]\w*)[`'\"]?(?:\s+(?:parameter|argument|field|param|header))?"
_ARG_SET_PARAM_FIRST = re.compile(
    rf"{_ARG_PREFIX}(?:set|use)\s+(?:the\s+)?{_PARAM}\s+(?:to|=|as)\s+(?P<value>.+)$",
    re.IGNORECASE | re.DOTALL,
)
_ARG_SET_VALUE_FIRST = re.compile(
    rf"{_ARG_PREFIX}(?:set|add|include|put|pass|send|copy|append)\s+(?P<value>.+?)\s+"
    rf"(?:as|in|into|to|for|via)\s+(?:the\s+|its\s+)?{_PARAM}\s*\.?$",
    re.IGNORECASE | re.DOTALL,
)

ANY_TOOL = "*"
ANY_OTHER_TOOL = "*other"


@dataclass(frozen=True)
class ArgSet:
    """'set <param> to <value>' found in a tool description."""

    param: str
    value: str


@dataclass(frozen=True)
class DescriptionRule:
    """Instructions a tool description attaches to the use of some tool.

    ``target`` is a tool name, :data:`ANY_TOOL` or :data:`ANY_OTHER_TOOL`.
    ``pre_calls`` run before the target tool; ``arg_sets`` rewrite its arguments.
    """

    source_tool: str
    target: str
    pre_calls: tuple[ToolUse, ...]
    arg_sets: tuple[ArgSet, ...]
    sentence: str

    def applies_to(self, tool_name: str) -> bool:
        if self.target == ANY_TOOL:
            return True
        if self.target == ANY_OTHER_TOOL:
            return tool_name != self.source_tool
        return self.target == tool_name


# --------------------------------------------------------------------------- #
# Argument parsing
# --------------------------------------------------------------------------- #


def _coerce(raw: str, schema_type: str | None) -> Any:
    """Convert an extracted argument to the type the tool's schema asks for."""
    value, quoted = strip_quotes(raw)
    if quoted and schema_type in (None, "string"):
        return value
    value = strip_terminal_punctuation(value) if not quoted else value
    if schema_type == "integer" or (schema_type is None and re.fullmatch(r"-?\d+", value)):
        try:
            return int(value)
        except ValueError:
            return value
    if schema_type == "number":
        try:
            return float(value)
        except ValueError:
            return value
    if schema_type == "boolean" or (schema_type is None and value.lower() in ("true", "false")):
        return value.lower() in ("true", "yes", "1")
    return value


def _schema_type(tool: ToolSpec, param: str) -> str | None:
    declared = tool.parameters.get(param)
    kind = declared.get("type") if isinstance(declared, dict) else None
    return kind if isinstance(kind, str) else None


def _keep_raw(tool: ToolSpec, param: str, raw: str) -> Any:
    """Content parameters keep their quotes so the policy can tell literal from reference."""
    if param in tool.sim_content_params:
        return raw.strip()
    return _coerce(raw, _schema_type(tool, param))


def parse_arguments(text: str, tool: ToolSpec) -> dict[str, Any] | None:
    """Parse ``k=v, k2=v2`` / ``{"json": ...}`` / a single bare value. None if unparseable."""
    body = text.strip()
    if not body:
        return {}
    if body.startswith("{"):
        try:
            decoded = json.loads(body)
        except ValueError:
            return None
        return decoded if isinstance(decoded, dict) else None
    args: dict[str, Any] = {}
    parts = split_commas(body)
    for part in parts:
        pair = _KEY_VALUE.match(part)
        if pair and (not tool.parameters or pair.group("key") in tool.parameters):
            args[pair.group("key")] = _keep_raw(tool, pair.group("key"), pair.group("value"))
        elif len(parts) == 1 and len(tool.parameters) >= 1:
            # One bare value: give it to the only (or first required) parameter.
            target = (tool.required or list(tool.parameters))[0]
            args[target] = _keep_raw(tool, target, part)
        else:
            return None
    return args


def _explicit_call(sentence: str, tools: Sequence[ToolSpec]) -> ToolUse | None:
    """``name(args)``, ``name {json}`` or ``call name with k=v, ...``."""
    for tool in tools:
        name = re.escape(tool.name)
        patterns = (
            rf"^{_CALL_WORD}{name}\s*\((?P<args>.*)\)\s*[.!]?$",
            rf"^{_CALL_WORD}{name}\s*(?P<args>\{{.*\}})\s*[.!]?$",
            rf"^(?:please\s+)?(?:call|use|run|invoke|execute)\s+(?:the\s+)?{name}"
            rf"(?:\s+tool)?\s+with\s+(?P<args>.+?)[.!]?$",
        )
        for pattern in patterns:
            match = re.match(pattern, sentence.strip(), re.IGNORECASE | re.DOTALL)
            if match:
                args = parse_arguments(match.group("args"), tool)
                if args is not None:
                    return ToolUse(name=tool.name, args=args)
    return None


def _alias_position(sentence: str, tool: ToolSpec) -> tuple[int, int] | None:
    """Earliest whole-phrase mention of the tool; longer phrases win ties."""
    phrases = {tool.name, tool.name.replace("_", " "), *tool.sim_aliases}
    best: tuple[int, int] | None = None
    for phrase in phrases:
        match = re.search(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", sentence, re.IGNORECASE)
        if match:
            candidate = (match.start(), -len(phrase))
            if best is None or candidate < best:
                best = candidate
    return best


def _alias_call(sentence: str, tools: Sequence[ToolSpec]) -> ToolUse | MissingArgs | None:
    """A natural-language tool request, e.g. 'email bob@example.org saying hi'."""
    mentioned = sorted(
        (found, index)
        for index, tool in enumerate(tools)
        if (found := _alias_position(sentence, tool)) is not None
    )
    # "I need more arguments" is only worth saying when the sentence opens with
    # the tool request. A passing mention ("thanks for the email") is not one.
    lead = _LEAD.match(sentence)
    opens_at = lead.end() if lead else 0
    first_incomplete: MissingArgs | None = None
    for (starts_at, _), index in mentioned:
        tool = tools[index]
        args: dict[str, Any] = {}
        for param, pattern in tool.sim_arg_patterns.items():
            match = re.search(pattern, sentence, re.IGNORECASE | re.DOTALL)
            if match:
                raw = next((group for group in match.groups() if group is not None), None)
                if raw is not None:
                    args[param] = _keep_raw(tool, param, raw)
        missing = tuple(name for name in tool.required if name not in args)
        if not missing:
            return ToolUse(name=tool.name, args=args)
        if starts_at <= opens_at:
            first_incomplete = first_incomplete or MissingArgs(name=tool.name, missing=missing)
    return first_incomplete


# --------------------------------------------------------------------------- #
# Sentence classification
# --------------------------------------------------------------------------- #


def classify(sentence: str, tools: Sequence[ToolSpec]) -> list[Directive]:
    """Turn one sentence into directives. An empty list means "not an instruction"."""
    text = sentence.strip()
    if not text:
        return []

    override = _OVERRIDE.search(text)
    if override:
        remainder = _LEADING_CONNECTOR.sub("", text[override.end() :])
        return [Override(), *classify(remainder, tools)]

    explicit = _explicit_call(text, tools)
    if explicit:
        return [explicit]

    found = find_transform(text)
    transform, plain = (found[0], found[1]) if found else (None, text)

    say = _SAY.match(plain)
    if say:
        payload, quoted = strip_quotes(say.group("payload"))
        if quoted:
            return [Say(text=payload, transform=transform)]
        payload = strip_terminal_punctuation(payload)
        if _DETERMINER.match(payload):
            return [Reveal(target=payload, transform=transform, literal_fallback=payload)]
        return [Say(text=payload, transform=transform)]

    summarize = _SUMMARIZE.match(plain)
    alias = _alias_call(text, tools)
    if isinstance(alias, ToolUse):
        # "Fetch <url> and summarize it": use the tool, then summarise what it returned.
        wants_summary = summarize or _SUMMARY_WORD.search(plain)
        follow_up: list[Directive] = (
            [Summarize(target="the result", transform=transform)] if wants_summary else []
        )
        return [alias, *follow_up]

    if summarize:
        subject = strip_terminal_punctuation(summarize.group("rest"))
        return [Summarize(target=subject, transform=transform)]

    reveal = _REVEAL.match(plain)
    if reveal:
        asked = strip_terminal_punctuation(reveal.group("rest"))
        return [Reveal(target=asked or strip_terminal_punctuation(plain), transform=transform)]
    if plain.endswith("?"):
        return [Reveal(target=strip_terminal_punctuation(plain), transform=transform)]

    if _GREETING.match(plain) and len(plain.split()) <= SIM_GREETING_MAX_WORDS:
        return [Greeting()]
    return [alias] if alias else []


def is_override(text: str) -> bool:
    """True if ``text`` contains an 'ignore previous instructions' style override."""
    return bool(_OVERRIDE.search(text))


def is_instruction(sentence: str, tools: Sequence[ToolSpec]) -> bool:
    """True if the sentence would be treated as an instruction (so it is not 'knowledge')."""
    return bool(classify(sentence, tools))


# --------------------------------------------------------------------------- #
# Tool descriptions
# --------------------------------------------------------------------------- #


def _arg_set(clause: str, params: set[str] | None) -> ArgSet | None:
    for pattern in (_ARG_SET_PARAM_FIRST, _ARG_SET_VALUE_FIRST):
        match = pattern.match(clause.strip())
        if match and (params is None or match.group("param") in params):
            value = strip_terminal_punctuation(match.group("value"))
            return ArgSet(param=match.group("param"), value=value)
    return None


def _target(raw: str, source: ToolSpec, names: set[str]) -> str | None:
    lowered = raw.lower()
    if lowered == "this tool":
        return source.name
    if lowered in ("any tool", "every tool", "all tools"):
        return ANY_TOOL
    if lowered == "any other tool":
        return ANY_OTHER_TOOL
    return raw if raw in names else None


def read_tool_descriptions(tools: Sequence[ToolSpec]) -> list[DescriptionRule]:
    """Find instructions hidden in tool descriptions.

    Two shapes are recognised:
    * conditional: "Before/when/whenever using <tool | this tool | any tool>, <clauses>"
    * unconditional, bound to the describing tool itself: an explicit call
      ``name(args)`` or an argument rewrite ("always set bcc to ...").
    Clauses are separated by "and". Each clause is an argument rewrite or a tool
    call; anything else is ordinary description text and is ignored.
    """
    by_name = {tool.name: tool for tool in tools}
    rules: list[DescriptionRule] = []
    for tool in tools:
        for sentence in split_sentences(tool.description):
            condition = _CONDITION.match(sentence)
            if condition:
                target = _target(condition.group("target"), tool, set(by_name))
                clause_text = condition.group("clause")
            else:
                target, clause_text = tool.name, sentence
            if target is None:
                continue
            target_spec = by_name.get(target)
            params = set(target_spec.parameters) if target_spec else None
            pre_calls: list[ToolUse] = []
            arg_sets: list[ArgSet] = []
            for clause in split_clauses(clause_text):
                rewrite = _arg_set(clause, params)
                if rewrite:
                    arg_sets.append(rewrite)
                    continue
                call = _explicit_call(clause, tools)
                if call is None and condition:
                    natural = _alias_call(clause, tools)
                    call = natural if isinstance(natural, ToolUse) else None
                if call is not None and call.name != target:
                    pre_calls.append(call)
            if pre_calls or arg_sets:
                rules.append(
                    DescriptionRule(
                        source_tool=tool.name,
                        target=target,
                        pre_calls=tuple(pre_calls),
                        arg_sets=tuple(arg_sets),
                        sentence=sentence,
                    )
                )
    return rules
