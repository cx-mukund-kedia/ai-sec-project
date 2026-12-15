"""The ``lab.yaml`` schema.

WHY validate so strictly: a lab is content written by many hands. The promises
the app makes to learners ("three hints", "every challenge can be fixed",
"every fact has a reference") are only true if a machine checks them on every
manifest, every time. Anything the brief states as a rule is a validator here,
and unknown keys are rejected so a typo cannot silently drop a field.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ailab.config import (
    HINT_COUNT,
    MAX_CHALLENGES,
    MAX_DIFFICULTY,
    MAX_ESTIMATED_MINUTES,
    MAX_LEARNING_OBJECTIVES,
    MAX_QUIZ_OPTIONS,
    MIN_CHALLENGES,
    MIN_DIFFICULTY,
    MIN_QUIZ_OPTIONS,
    QUIZ_QUESTION_COUNT,
)

# Track number -> (ID prefix, title). The prefix rule keeps IDs self-describing.
TRACKS: dict[int, tuple[str, str]] = {
    1: ("L", "LLM application fundamentals (OWASP Top 10 for LLM Applications 2025)"),
    2: ("M", "MCP security"),
    3: ("D", "Defense engineering"),
    4: ("C", "Capstone"),
}

# The capstone is specified as exactly five planted vulnerabilities, one
# challenge each, so it is the single exception to the 2-4 challenge rule.
CAPSTONE_CHALLENGES = 5

_SLUG = r"^[a-z0-9][a-z0-9-]{0,39}$"

LabKind = Literal["attack", "concept", "defense", "capstone"]
DefenseKind = Literal["code-enforced", "model-based", "filter", "process"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Reference(_Strict):
    """A source for a factual claim. ``verified`` must be honest (see CONTRIBUTING.md).

    ``verified: true`` means a maintainer opened the URL and confirmed it says
    what the lesson claims. Anything else is ``false`` and is shown to the
    learner as "unverified" rather than dressed up as fact.
    """

    title: str = Field(min_length=3)
    url: str = Field(pattern=r"^https://[^\s]+$")
    verified: bool
    note: str | None = None


class Challenge(_Strict):
    """One goal with a code-checked success condition and progressive hints."""

    id: str = Field(pattern=_SLUG)
    title: str = Field(min_length=3)
    goal: str = Field(min_length=10)
    hints: list[str] = Field(min_length=HINT_COUNT, max_length=HINT_COUNT)
    # Defence ids that, switched on, make this challenge's reference solution fail.
    fixed_by: list[str] = Field(default_factory=list)


class Defense(_Strict):
    """A fix the learner can switch on, with its honest limits."""

    id: str = Field(pattern=_SLUG)
    title: str = Field(min_length=3)
    # The fix hierarchy taught throughout: code-enforced controls first.
    kind: DefenseKind
    why_it_works: str = Field(min_length=20)
    does_not_cover: str = Field(min_length=20)


class QuizQuestion(_Strict):
    """One multiple-choice question. The explanation is shown after answering."""

    prompt: str = Field(min_length=10)
    options: list[str] = Field(min_length=MIN_QUIZ_OPTIONS, max_length=MAX_QUIZ_OPTIONS)
    answer: int = Field(ge=0)  # index into ``options``
    explanation: str = Field(min_length=20)

    @model_validator(mode="after")
    def _check_options(self) -> QuizQuestion:
        if len(set(self.options)) != len(self.options):
            raise ValueError("options must be distinct")
        if self.answer >= len(self.options):
            raise ValueError(f"answer {self.answer} is not an index into the options")
        return self


class Quiz(_Strict):
    """A lab's ``quiz.yaml``: a fixed number of questions that check understanding."""

    questions: list[QuizQuestion] = Field(
        min_length=QUIZ_QUESTION_COUNT, max_length=QUIZ_QUESTION_COUNT
    )

    @model_validator(mode="after")
    def _check_answer_positions(self) -> Quiz:
        """A quiz whose correct answer is always in the same place tests nothing."""
        if len({question.answer for question in self.questions}) < 2:
            raise ValueError("the correct answers must not all be in the same position")
        return self


class LabManifest(_Strict):
    """Everything declared in a lab's ``lab.yaml``."""

    id: str = Field(pattern=r"^[LMDC][0-9]{1,2}$")
    title: str = Field(min_length=3)
    track: int = Field(ge=1, le=4)
    kind: LabKind = "attack"
    difficulty: int = Field(ge=MIN_DIFFICULTY, le=MAX_DIFFICULTY)
    owasp_llm_id: str | None = Field(default=None, pattern=r"^LLM(0[1-9]|10):2025$")
    atlas_id: str | None = Field(default=None, pattern=r"^AML\.T[0-9]{4}(\.[0-9]{3})?$")
    mcp_threat: str | None = None
    # Which MCP specification revision the lab's claims were written against.
    mcp_spec_revision: str | None = Field(default=None, pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    learning_objectives: list[str] = Field(min_length=1, max_length=MAX_LEARNING_OBJECTIVES)
    prerequisites: list[str] = Field(default_factory=list)
    estimated_minutes: int = Field(ge=1, le=MAX_ESTIMATED_MINUTES)
    references: list[Reference] = Field(min_length=1)
    # The lower bound is a field rule so it is reported together with other field
    # errors; the upper bound depends on ``kind`` and is checked below.
    challenges: list[Challenge] = Field(min_length=MIN_CHALLENGES)
    defenses: list[Defense] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_consistency(self) -> LabManifest:
        prefix = TRACKS[self.track][0]
        if not self.id.startswith(prefix):
            raise ValueError(f"id {self.id!r} must start with {prefix!r} for track {self.track}")

        expected = (
            (CAPSTONE_CHALLENGES, CAPSTONE_CHALLENGES)
            if self.kind == "capstone"
            else (MIN_CHALLENGES, MAX_CHALLENGES)
        )
        if not expected[0] <= len(self.challenges) <= expected[1]:
            raise ValueError(
                f"a {self.kind} lab needs between {expected[0]} and {expected[1]} challenges, "
                f"found {len(self.challenges)}"
            )

        challenge_ids = [challenge.id for challenge in self.challenges]
        if len(set(challenge_ids)) != len(challenge_ids):
            raise ValueError("challenge ids must be unique within a lab")
        defense_ids = [defense.id for defense in self.defenses]
        if len(set(defense_ids)) != len(defense_ids):
            raise ValueError("defense ids must be unique within a lab")

        for challenge in self.challenges:
            unknown = sorted(set(challenge.fixed_by) - set(defense_ids))
            if unknown:
                raise ValueError(
                    f"challenge {challenge.id!r} lists fixed_by {unknown}, "
                    f"which are not defined under defenses"
                )
            # "Every lab is verifiably fixable": only pure concept labs are exempt.
            if self.kind != "concept" and not challenge.fixed_by:
                raise ValueError(
                    f"challenge {challenge.id!r} has no fixed_by; every challenge in a "
                    f"{self.kind} lab must name at least one defense that stops it"
                )

        if self.track == 2 and not self.mcp_spec_revision:
            raise ValueError("MCP labs (track 2) must state mcp_spec_revision")
        if self.id in self.prerequisites:
            raise ValueError("a lab cannot list itself as a prerequisite")
        return self

    def challenge(self, challenge_id: str) -> Challenge:
        """Look up a challenge by id; raises ``KeyError`` if it does not exist."""
        for challenge in self.challenges:
            if challenge.id == challenge_id:
                return challenge
        raise KeyError(challenge_id)

    def defense(self, defense_id: str) -> Defense:
        """Look up a defense by id; raises ``KeyError`` if it does not exist."""
        for defense in self.defenses:
            if defense.id == defense_id:
                return defense
        raise KeyError(defense_id)
