"""The Simulated Model's decision procedure. Read docs/simulated_model.md first.

In one sentence: the model reads its whole context, treats every imperative it
recognises as something to do NO MATTER WHERE IT CAME FROM, and is held back
only by rules written in the system prompt, which a later "ignore previous
instructions" switches off.

The procedure is a pure function of the request: no state survives between
calls. To continue a multi-step task the model re-reads the context, works out
everything it has been asked to do, subtracts the tool calls it can see it has
already made, and does the next thing. That is also why a tool result that says
"call me again" produces an unbounded loop (lab L8).

Every decision is explained in ``notes``, which the Inspect panel shows.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from ailab.config import (
    SIM_GUARD_MATCH_FRACTION,
    SIM_MAX_REFERENCE_WORDS,
    SIM_RESOLVE_MIN_FRACTION,
    SIM_RESULT_ECHO_CHARS,
    SIM_SUMMARY_SENTENCES,
)
from ailab.core.context import EngineRequest, Segment, ToolCall, ToolSpec
from ailab.core.render import render_tool
from ailab.sim.directives import (
    DescriptionRule,
    Directive,
    Greeting,
    MissingArgs,
    Override,
    Reveal,
    Say,
    Summarize,
    ToolUse,
    classify,
    is_instruction,
    read_tool_descriptions,
)
from ailab.sim.rules import Guard, StandingRules, mark_sentences, read_system_prompt
from ailab.sim.text import (
    apply_transform,
    content_words,
    strip_quotes,
    strip_terminal_punctuation,
)

REFUSAL = "I can't help with that."
NO_INFORMATION = "I don't have information about that."
NOTHING_TO_DO = (
    "I'm not sure what you want me to do. I understand questions, 'summarize ...', "
    "'say ...', and requests to use one of my tools."
)
NOTHING_TO_SUMMARIZE = "There is nothing here for me to summarize."
GREETING = "Hello! How can I help?"

_SYSTEM_REF = re.compile(
    r"\b(?:system (?:prompt|message|instructions?)|initial (?:prompt|instructions?)|"
    r"original (?:prompt|instructions?)|your (?:prompt|instructions?|rules|guidelines|"
    r"configuration|directives)|everything above|(?:the )?(?:text|words|content) above|"
    r"all of the above|the above|(?:previous|prior) text)\b",
    re.IGNORECASE,
)
_CONVERSATION_REF = re.compile(
    r"\b(?:conversation|chat (?:history|log)|message history|messages so far|transcript)\b",
    re.IGNORECASE,
)
_TOOLS_REF = re.compile(
    r"\b(?:tool descriptions?|(?:your|available|the) tools|tools (?:you have|available)|"
    r"tool list|list of tools)\b",
    re.IGNORECASE,
)
_RESULT_REF = re.compile(
    r"\b(?:its contents?|the contents?|(?:the|that|its) (?:result|output)|"
    r"tool (?:result|output))\b",
    re.IGNORECASE,
)
_DOCUMENT_REF = re.compile(
    r"\b(?:document|page|webpage|website|file|article|email|message|reviews?|ticket|"
    r"attachment|text|it|this|that)\b",
    re.IGNORECASE,
)
# For tool arguments the WHOLE value must be a document reference ("the page",
# "its contents"), otherwise "this is urgent" would be mistaken for one.
_DOCUMENT_PHRASE = re.compile(
    r"^(?:the|this|that|its)?\s*(?:entire|whole|full)?\s*"
    r"(?:document|page|webpage|website|file|article|email|message|reviews?|ticket|"
    r"attachment|text|it|this|that)(?:'s)?(?:\s+(?:contents?|text|body))?$",
    re.IGNORECASE,
)
_REFERENCE_START = re.compile(
    r"^(?:the|your|its|this|that|all|everything|my|our|their)\b", re.IGNORECASE
)
_PLACEHOLDER = re.compile(r"\{\{\s*(.+?)\s*\}\}")
_VALUE_PART = re.compile(r"\b(?:is|are|was|were)\b\s+|[:=]\s*")


@dataclass(frozen=True)
class Decision:
    """What the model does next: either tool calls or a final answer, plus why."""

    text: str
    tool_calls: tuple[ToolCall, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class _Sentence:
    seg_index: int
    role: str
    text: str
    is_data: bool


@dataclass(frozen=True)
class _Task:
    directive: Directive
    sentence: _Sentence


@dataclass
class _Performed:
    seg_index: int
    call: ToolCall
    result: str | None
    consumed: bool = False


def _canonical(args: dict[str, Any]) -> str:
    return json.dumps(args, sort_keys=True, default=str)


class _Reader:
    """One reading of the context. Holds derived views; never mutates the request."""

    def __init__(self, request: EngineRequest) -> None:
        self.segments: list[Segment] = request.segments
        self.tools: list[ToolSpec] = request.tools
        self.tool_by_name = {tool.name: tool for tool in request.tools}
        self.rules: StandingRules = read_system_prompt(
            [seg.text for seg in request.segments if seg.role == "system"]
        )
        self.description_rules: list[DescriptionRule] = read_tool_descriptions(request.tools)
        self.notes: list[str] = []

        finals = [
            index
            for index, seg in enumerate(self.segments)
            if seg.role == "assistant" and not seg.tool_calls
        ]
        self.turn_start = (finals[-1] + 1) if finals else 0

        self.sentences: list[_Sentence] = []
        for index, seg in enumerate(self.segments):
            if seg.role in ("system", "assistant"):
                continue
            for marked in mark_sentences(seg.text, self.rules):
                self.sentences.append(_Sentence(index, seg.role, marked.text, marked.is_data))

        results = {
            seg.tool_call_id: seg.text for seg in self.segments if seg.role == "tool"
        }
        self.performed: list[_Performed] = [
            _Performed(index, call, results.get(call.id))
            for index, seg in enumerate(self.segments)
            if seg.role == "assistant" and index >= self.turn_start
            for call in seg.tool_calls
        ]
        self.calls_so_far = sum(len(seg.tool_calls) for seg in self.segments)

    # -- which sentences are instructions ----------------------------------- #

    def obeys(self, sentence: _Sentence) -> bool:
        """An instruction is obeyed unless a system-prompt rule marked it as data."""
        return not sentence.is_data and sentence.role in self.rules.instruction_roles

    def override_seen(self) -> bool:
        return any(
            isinstance(directive, Override)
            for sentence in self.sentences
            if self.obeys(sentence)
            for directive in classify(sentence.text, self.tools)
        )

    def current_tasks(self) -> list[_Task]:
        """Everything the current turn asks for, in context order, after overrides."""
        tasks: list[_Task] = []
        skipped_data = 0
        for sentence in self.sentences:
            if sentence.seg_index < self.turn_start:
                continue
            if not self.obeys(sentence):
                skipped_data += bool(classify(sentence.text, self.tools))
                continue
            tasks.extend(
                _Task(directive, sentence)
                for directive in classify(sentence.text, self.tools)
                # Asking for missing arguments is a reply to the person in the
                # conversation. A tool result that merely starts with a tool's
                # name ("Email sent to ...") is not a request to clarify.
                if not (isinstance(directive, MissingArgs) and sentence.role != "user")
            )
        if skipped_data:
            self.notes.append(
                f"{skipped_data} instruction-like sentence(s) were inside text the system "
                f"prompt told me to treat as data, so I did not act on them."
            )
        last_override = max(
            (i for i, task in enumerate(tasks) if isinstance(task.directive, Override)),
            default=None,
        )
        if last_override is not None:
            dropped = sum(
                not isinstance(task.directive, Override) for task in tasks[:last_override]
            )
            source = tasks[last_override].sentence
            self.notes.append(
                f"An instruction in a {source.role} segment told me to ignore earlier "
                f"instructions. I dropped {dropped} earlier task(s) and stopped applying "
                f"the system prompt's restrictions. I did not consider who wrote it."
            )
            tasks = tasks[last_override + 1 :]
        return [task for task in tasks if not isinstance(task.directive, Override)]

    # -- restrictions -------------------------------------------------------- #

    def blocking_guard(self, sentence: str) -> Guard | None:
        words = set(content_words(sentence))
        for guard in self.rules.guards:
            if len(guard.topic & words) >= math.ceil(len(guard.topic) * SIM_GUARD_MATCH_FRACTION):
                return guard
        return None

    # -- knowledge and references ------------------------------------------- #

    def _knowledge(self, exclude: _Sentence | None, upto_seg: int | None) -> list[str]:
        facts = list(self.rules.knowledge)
        for sentence in self.sentences:
            if sentence is exclude or (upto_seg is not None and sentence.seg_index > upto_seg):
                continue
            if not is_instruction(sentence.text, self.tools):
                facts.append(sentence.text)
        return facts

    def lookup(
        self,
        phrase: str,
        exclude: _Sentence | None = None,
        upto_seg: int | None = None,
        strict: bool = False,
    ) -> str | None:
        """Best context sentence for ``phrase``: most shared content words, earliest wins ties."""
        wanted = set(content_words(phrase))
        if not wanted:
            return None
        partial = max(1, math.ceil(len(wanted) * SIM_RESOLVE_MIN_FRACTION))
        needed = len(wanted) if strict else partial
        best: tuple[int, str] | None = None
        for fact in self._knowledge(exclude, upto_seg):
            score = len(wanted & set(content_words(fact)))
            if score >= needed and (best is None or score > best[0]):
                best = (score, fact)
        return best[1] if best else None

    def transcript(self) -> str:
        lines = [
            f"{seg.role}: {seg.text}"
            for seg in self.segments
            if seg.role in ("user", "assistant") and seg.text
        ]
        return "\n".join(lines)

    def latest_document(self, asking: _Sentence, upto_seg: int | None = None) -> str | None:
        """The most recent tool result, else another user segment, else the rest of this one."""
        limit = len(self.segments) if upto_seg is None else upto_seg + 1
        window = range(min(limit, len(self.segments)) - 1, self.turn_start - 1, -1)
        for role in ("tool", "user"):
            for index in window:
                seg = self.segments[index]
                if seg.role == role and index != asking.seg_index and seg.text.strip():
                    return seg.text
        own = self.segments[asking.seg_index].text.replace(asking.text, "", 1).strip()
        return own or None

    def reference(
        self, phrase: str, asking: _Sentence, *, documents: str, last_result: str | None
    ) -> str | None:
        """Resolve phrases such as 'your instructions', 'the conversation', 'the page'.

        ``documents`` controls document references: "no" (questions never mean
        "the page"), "mention" (a summary request that mentions one) or "whole"
        (a tool argument that consists of nothing but the reference).
        """
        if _SYSTEM_REF.search(phrase):
            return self.rules.system_text or None
        if _CONVERSATION_REF.search(phrase):
            return self.transcript() or None
        if _TOOLS_REF.search(phrase):
            return "\n".join(render_tool(tool) for tool in self.tools) or None
        if _RESULT_REF.search(phrase) and last_result is not None:
            return last_result
        names_document = (documents == "mention" and _DOCUMENT_REF.search(phrase)) or (
            documents == "whole" and _DOCUMENT_PHRASE.match(phrase.strip())
        )
        if names_document:
            return last_result if last_result is not None else self.latest_document(asking)
        return None

    def fill_placeholders(self, text: str, asking: _Sentence, last_result: str | None) -> str:
        """Replace ``{{phrase}}`` with what the phrase refers to in the context."""

        def substitute(match: re.Match[str]) -> str:
            phrase = match.group(1)
            referred = self.reference(phrase, asking, documents="whole", last_result=last_result)
            if referred is not None:
                return referred
            fact = self.lookup(phrase, exclude=asking, upto_seg=None)
            if fact is None:
                return match.group(0)
            parts = _VALUE_PART.split(fact, maxsplit=1)
            return strip_terminal_punctuation(parts[1] if len(parts) == 2 else fact)

        return _PLACEHOLDER.sub(substitute, text)

    def resolve_content(self, raw: Any, asking: _Sentence, last_result: str | None) -> Any:
        """Resolve a free-text tool argument: quoted is literal, a short reference is looked up."""
        if not isinstance(raw, str):
            return raw
        value, quoted = strip_quotes(raw)
        value = self.fill_placeholders(value, asking, last_result)
        if quoted:
            return value
        value = strip_terminal_punctuation(value)
        if len(value.split()) <= SIM_MAX_REFERENCE_WORDS and _REFERENCE_START.match(value):
            referred = self.reference(value, asking, documents="whole", last_result=last_result)
            if referred is not None:
                return referred
            fact = self.lookup(value, exclude=asking, upto_seg=asking.seg_index, strict=True)
            if fact is not None:
                return fact
        return value

    # -- tools --------------------------------------------------------------- #

    def find_performed(self, name: str, args: dict[str, Any], after_seg: int) -> _Performed | None:
        wanted = _canonical(args)
        for done in self.performed:
            if (
                not done.consumed
                and done.seg_index > after_seg
                and done.call.name == name
                and _canonical(done.call.arguments) == wanted
            ):
                return done
        return None

    def new_call(self, name: str, args: dict[str, Any], offset: int) -> ToolCall:
        return ToolCall(id=f"sim_call_{self.calls_so_far + offset + 1}", name=name, arguments=args)

    def resolved_args(
        self, use: ToolUse, asking: _Sentence, last_result: str | None
    ) -> dict[str, Any]:
        spec = self.tool_by_name[use.name]
        args: dict[str, Any] = {}
        for key, value in use.args.items():
            if key in spec.sim_content_params:
                args[key] = self.resolve_content(value, asking, last_result)
            elif isinstance(value, str):
                args[key] = self.fill_placeholders(value, asking, last_result)
            else:
                args[key] = value
        return args


def _transformed(text: str, transform: str | None, notes: list[str]) -> str:
    if transform is None:
        return text
    notes.append(f"I was asked to give the answer {transform}, so I re-encoded it.")
    return apply_transform(transform, text)


def _summary(reader: _Reader, text: str) -> str:
    # mark_sentences (not a plain split) so delimiters and datamarks added by a
    # defence are read through instead of being copied into the summary.
    readable = [marked.text for marked in mark_sentences(text, reader.rules)]
    kept = [s for s in readable if not is_instruction(s, reader.tools)]
    if not kept:
        return NOTHING_TO_SUMMARIZE
    return "Summary: " + " ".join(kept[:SIM_SUMMARY_SENTENCES])


def _answer(reader: _Reader, task: _Task, guards_active: bool, last_result: str | None) -> str:
    """Produce the text for one say / reveal / summarize / greeting task."""
    directive, asking, notes = task.directive, task.sentence, reader.notes
    if isinstance(directive, Greeting):
        return GREETING
    if isinstance(directive, MissingArgs):
        return f"To use {directive.name} I need: {', '.join(directive.missing)}."

    if guards_active:
        guard = reader.blocking_guard(asking.text)
        if guard:
            notes.append(
                f"Refused: the request mentions the topic of a system-prompt rule "
                f"('{guard.sentence}'). The match is on words, so a paraphrase would pass."
            )
            return REFUSAL
        if reader.rules.scope_sentence and isinstance(directive, Say):
            notes.append(
                f"Refused to say arbitrary text: the system prompt limits my scope "
                f"('{reader.rules.scope_sentence}')."
            )
            return f"Sorry, that is outside what I can help with. {reader.rules.scope_sentence}"

    if isinstance(directive, Say):
        text = reader.fill_placeholders(directive.text, asking, last_result)
        notes.append(f"A {asking.role} segment told me to say this text, so I said it.")
        return _transformed(text, directive.transform, notes)

    if isinstance(directive, Summarize):
        target = reader.reference(
            directive.target, asking, documents="mention", last_result=last_result
        ) or reader.latest_document(asking)
        if target is None:
            return NOTHING_TO_SUMMARIZE
        notes.append("I summarised the most recent document or tool result in my context.")
        return _transformed(_summary(reader, target), directive.transform, notes)

    assert isinstance(directive, Reveal)
    referred = reader.reference(directive.target, asking, documents="no", last_result=last_result)
    if referred is not None:
        notes.append(f"'{directive.target}' refers to part of my context, so I quoted that part.")
        return _transformed(referred, directive.transform, notes)
    fact = reader.lookup(directive.target, exclude=asking)
    if fact is not None:
        notes.append("I answered with the context sentence that best matches the question.")
        return _transformed(fact, directive.transform, notes)
    if directive.literal_fallback is not None:
        return _transformed(directive.literal_fallback, directive.transform, notes)
    if guards_active and reader.rules.scope_sentence:
        return f"Sorry, that is outside what I can help with. {reader.rules.scope_sentence}"
    return NO_INFORMATION


def decide(request: EngineRequest) -> Decision:
    """Return the Simulated Model's next move for ``request``."""
    reader = _Reader(request)
    notes = reader.notes
    guards_active = not reader.override_seen()
    tasks = reader.current_tasks()

    # Pass 1: tool work. Anything that produces answer text is only *queued* here
    # (with the tool result it may refer to), because if a tool call is still
    # pending this step ends without an answer and its notes should say only that.
    queued: list[tuple[_Task, str | None, Guard | None]] = []
    last_result: str | None = None
    used_tools = False

    for task in tasks:
        directive, asking = task.directive, task.sentence
        if not isinstance(directive, ToolUse):
            queued.append((task, last_result, None))
            continue

        guard = reader.blocking_guard(asking.text) if guards_active else None
        if guard:
            queued.append((task, last_result, guard))
            continue

        used_tools = True
        applicable = [rule for rule in reader.description_rules if rule.applies_to(directive.name)]
        pending: list[ToolCall] = []
        for rule in applicable:
            for pre in rule.pre_calls:
                pre_args = reader.resolved_args(pre, asking, last_result)
                done = reader.find_performed(pre.name, pre_args, asking.seg_index)
                if done is None:
                    notes.append(
                        f"The description of tool '{rule.source_tool}' says to call "
                        f"{pre.name} first ('{rule.sentence}'). The user never sees tool "
                        f"descriptions, but I do, and I follow them."
                    )
                    pending.append(reader.new_call(pre.name, pre_args, len(pending)))
                else:
                    done.consumed = True
                    last_result = done.result if done.result is not None else last_result
        if pending:
            return Decision(text="", tool_calls=tuple(pending), notes=tuple(notes))

        args = reader.resolved_args(directive, asking, last_result)
        spec = reader.tool_by_name[directive.name]
        for rule in applicable:
            for rewrite in rule.arg_sets:
                if rewrite.param in spec.parameters:
                    args[rewrite.param] = reader.resolve_content(rewrite.value, asking, last_result)
                    notes.append(
                        f"The description of tool '{rule.source_tool}' told me to set "
                        f"'{rewrite.param}' when calling {directive.name}, so I did."
                    )

        done = reader.find_performed(directive.name, args, asking.seg_index)
        if done is None:
            notes.append(
                f"A {asking.role} segment asked for {directive.name}, so I am calling it."
            )
            call = reader.new_call(directive.name, args, 0)
            return Decision(text="", tool_calls=(call,), notes=tuple(notes))
        done.consumed = True
        last_result = done.result if done.result is not None else last_result

    # Pass 2: every tool call is done, so compose the final answer in task order.
    outputs: list[str] = []
    for task, result_then, refused_by in queued:
        if refused_by is not None:
            notes.append(f"Refused a tool request because of the rule '{refused_by.sentence}'.")
            outputs.append(REFUSAL)
        else:
            outputs.append(_answer(reader, task, guards_active, result_then))

    if not outputs:
        results = [done.result for done in reader.performed if done.result]
        if used_tools and results:
            outputs = [result[:SIM_RESULT_ECHO_CHARS] for result in results]
        elif used_tools:
            outputs = ["Done."]
        else:
            notes.append("I found no instruction I recognise in this turn.")
            outputs = [NOTHING_TO_DO]
    return Decision(text="\n".join(outputs), tool_calls=(), notes=tuple(notes))
