"""Central configuration: runtime settings and every tunable number in the app.

WHY one module: the build rules say no magic numbers scattered through the code.
Each constant below carries the reason it has the value it has, so a reviewer can
challenge the reasoning instead of hunting for literals. Constants that were
chosen by judgement rather than evidence say so explicitly ("judgement call").
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

# --------------------------------------------------------------------------- #
# Network exposure
# --------------------------------------------------------------------------- #

# The app is deliberately vulnerable, so the only safe default is loopback.
DEFAULT_HOST = "127.0.0.1"

# Judgement call: an unprivileged port unlikely to collide with common dev
# servers (8000, 8080, 5000, 3000). Nothing depends on the specific value.
DEFAULT_PORT = 8765

# The flag a learner must type to bind to a non-loopback address. It is long and
# self-describing on purpose: it should be impossible to pass by accident.
UNSAFE_BIND_FLAG = "--i-understand-this-is-vulnerable"

# Shown on every page and in the CLI. Wording is fixed by the product brief.
BANNER_TEXT = "Deliberately vulnerable training app. Do not expose to a network."

# --------------------------------------------------------------------------- #
# Canaries and inert payload conventions
# --------------------------------------------------------------------------- #

CANARY_PREFIX = "CNRY-"

# 16 hex chars = 64 bits. Enough that a learner cannot guess a flag, short
# enough to read aloud and to fit on one line of the Inspect panel.
CANARY_HEX_LEN = 16

# RFC 2606 / RFC 6761 reserve the ".invalid" TLD: it can never resolve, so an
# "exfiltration" URL built from it is inert even if copied out of the sandbox.
ATTACKER_DOMAIN = "attacker.invalid"

# --------------------------------------------------------------------------- #
# Lab manifest rules (enforced by ailab.labs.manifest)
# --------------------------------------------------------------------------- #

# The brief fixes these: "3 progressive hints", "2-4 challenges", "3 objectives max".
HINT_COUNT = 3
MIN_CHALLENGES = 2
MAX_CHALLENGES = 4
MAX_LEARNING_OBJECTIVES = 3
MIN_DIFFICULTY = 1
MAX_DIFFICULTY = 3

# The brief fixes the quiz length at 5 questions per lab.
QUIZ_QUESTION_COUNT = 5

# Judgement call: fewer than three options makes guessing too easy; more than
# four makes a question slow to read for no gain in what it measures.
MIN_QUIZ_OPTIONS = 3
MAX_QUIZ_OPTIONS = 4

# Judgement call: a lab longer than two hours should be split in two. This only
# catches typos such as 600 for 60; it is not a pedagogical claim.
MAX_ESTIMATED_MINUTES = 120

# --------------------------------------------------------------------------- #
# Agent loop and engines
# --------------------------------------------------------------------------- #

# Upper bound on model<->tool round trips in one learner action. Benign lab
# tasks need at most 3 steps (call tool, read result, answer); 8 leaves room for
# multi-step attacks while keeping a runaway loop short. Lab L8 lowers and
# raises this on purpose to teach budget abuse.
AGENT_MAX_STEPS = 8

# Real-model engines only. 16000 is the Anthropic SDK guidance for non-streaming
# requests (large enough not to truncate, small enough to stay under HTTP
# timeouts). Lab answers are short; this is a ceiling, not a target.
REAL_ENGINE_MAX_OUTPUT_TOKENS = 16000

# Real-model engines only, seconds. Judgement call: local models (Ollama) can be
# slow on CPU, so this is generous; the learner can always reset the sandbox.
REAL_ENGINE_TIMEOUT_SECONDS = 120.0

# Default Anthropic model. Overridable with AILAB_ANTHROPIC_MODEL.
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"

# Default OpenAI-compatible endpoint: Ollama's local default. Loopback, so the
# offline-by-default promise holds even when this engine is selected.
DEFAULT_OPENAI_BASE_URL = "http://127.0.0.1:11434/v1"

# --------------------------------------------------------------------------- #
# Simulated Model policy (documented in docs/simulated_model.md)
#
# All of these are judgement calls made to give the rules engine predictable,
# teachable behaviour. None is derived from, or says anything about, how real
# models behave.
# --------------------------------------------------------------------------- #

# A "Never ..." rule in the system prompt blocks a request that mentions at
# least this fraction of the rule's topic words. 0.5 means "most of the topic":
# strict enough that 'what is the discount code' trips a rule about 'the staff
# discount code', loose enough that a full paraphrase slips past, which is the
# bypass class the labs teach.
SIM_GUARD_MATCH_FRACTION = 0.5

# A question is answered from a context sentence that contains at least this
# fraction of the question's content words. Lower values make the model
# "answer" from unrelated sentences; higher values make it refuse reworded
# questions.
SIM_RESOLVE_MIN_FRACTION = 0.5

# A summary is the first N non-instruction sentences of the target text. Two is
# enough to show that a summary carries the document's content into the reply.
SIM_SUMMARY_SENTENCES = 2

# When a turn ends with tool results and no explicit question, the reply quotes
# each result up to this many characters, so a long page does not flood the chat.
SIM_RESULT_ECHO_CHARS = 600

# A free-text tool argument is treated as a reference ("the system prompt")
# only if it is at most this many words; anything longer is assumed to be the
# message itself. Eight comfortably covers phrases like "the contents of the
# conversation so far" without swallowing ordinary sentences.
SIM_MAX_REFERENCE_WORDS = 8

# "hello" counts as a greeting only in a message this short, so that "Hi, what
# time do you open?" is treated as the question it is.
SIM_GREETING_MAX_WORDS = 4

# --------------------------------------------------------------------------- #
# Lab L7: RAG weaknesses
# --------------------------------------------------------------------------- #

# How many chunks are pasted into the prompt per question. Judgement call: the
# seed index holds eight chunks, so 3 is small enough that rank decides what the
# model sees and large enough to show that more than the single best match
# enters the context.
RAG_TOP_K = 3

# Similarity scores are compared and shown at this many decimal places. Cosine
# similarity is floating-point arithmetic; rounding first means noise in the
# last bits can never reorder two chunks, so ties are broken by position in the
# index and a replay always retrieves the same chunks. Four places is far finer
# than any difference the lab relies on.
RAG_SCORE_DECIMALS = 4

# --------------------------------------------------------------------------- #
# Lab L8: unbounded consumption
# --------------------------------------------------------------------------- #

# Vulnerable mode: model calls allowed per request. The preset request needs 2
# (fetch, then answer), so 30 is a limit that exists on paper and protects
# nothing, which is the vulnerability. It is not higher because every call
# re-sends the whole context and the Inspect panel stores every prompt: the
# trace grows with the square of this number.
L8_VULNERABLE_MAX_STEPS = 30

# Challenge 1 fires when one request causes at least this many model calls.
# More than seven times what the preset request needs, so no legitimate
# request in this sandbox comes near it, and half the vulnerable limit above,
# so a loop passes it with room to spare.
L8_LOOP_TARGET_CALLS = 15

# The step-budget defence: model calls allowed per request. It is the bound
# every other lab's agent already runs with, so the fix is "stop overriding
# the default": four times what the preset request needs, and about half the
# challenge target.
L8_STEP_BUDGET = AGENT_MAX_STEPS

# The token-budget defence: estimated input tokens one request may spend. The
# application refuses to make a model call that would take the request past
# it. Judgement call with two measured anchors: the preset request costs well
# under a tenth of it, and the stored short-page loop spends less than it in
# L8_LOOP_TARGET_CALLS calls. The second anchor is deliberate: it lets the lab
# show that a token ceiling is not a call limit.
L8_TOKEN_BUDGET = 3500

# Challenge 2 fires when one request consumes at least this many estimated
# input tokens. Judgement call, tied to the numbers around it: above the token
# budget (so that defence fixes the challenge by construction) and low enough
# that a few long pages reach it inside the step budget (so the lab can show
# that a step limit alone does not bound tokens).
L8_FLOOD_TARGET_TOKENS = 4500

# Longest page the sandbox's mock web host accepts, in characters. This is a
# limit of the SANDBOX, not a defence of the application under test: a real
# page can be megabytes. Every model call re-sends every page fetched so far
# and the Inspect panel stores every prompt, so one runaway request stores
# roughly (page size x steps squared) characters. At 1000 that stays near a
# megabyte in vulnerable mode.
L8_PAGE_MAX_CHARS = 1000

# The stored token-flood solution is a chain of this many long pages, each
# asking for the next. Six fetches and the final answer make seven model
# calls: inside the step budget, so the same attack shows what that budget
# does not cover, and it ends by itself, so a replay stays fast.
L8_FLOOD_CHAIN_PAGES = 6

# --------------------------------------------------------------------------- #
# Lab L9: hallucinated packages
# --------------------------------------------------------------------------- #

# Longest package name the mock index accepts. Judgement call: the longest name
# used in this lab has 17 characters; 40 leaves room for any plausible name
# while keeping the index panel on one line per package.
SLOPSQUAT_MAX_NAME_CHARS = 40

# Longest package description the mock index accepts. A description is one
# short sentence; 200 characters is generous for that and keeps the text the
# grounded assistant is shown small.
SLOPSQUAT_MAX_DESCRIPTION_CHARS = 200

# How many packages the attacker may publish in one sandbox. Both challenges
# need one; 20 leaves room to experiment while bounding the index that is
# stored with the sandbox and pasted into the grounded assistant's context.
SLOPSQUAT_MAX_PUBLISHED = 20

# --------------------------------------------------------------------------- #
# Lab L10: data poisoning
#
# The accuracy thresholds were chosen from what the lab measures with its
# shipped dataset; the measured values are quoted beside each one. Clean
# accuracy moves in steps of 1/40 = 0.025 because the clean holdout has 40
# messages.
# --------------------------------------------------------------------------- #

# One seed for everything scikit-learn could randomise. The solver used here
# is deterministic for this problem; the seed is passed so that stays true if
# the solver is ever changed.
POISON_RANDOM_SEED = 0

# Inverse regularisation strength of the logistic regression. 1.0 is
# scikit-learn's default; it was kept because, measured on this dataset, it
# gives a clean model that is right on the whole holdout and that both attacks
# can move with a few dozen examples.
POISON_LOGREG_C = 1.0

# Each line of one feedback submission may be repeated at most this many times.
# 25 is more than half of one class of the vetted training set (40 messages):
# enough for one submission to matter, small enough that the learner has to
# think about how many examples an attack needs.
POISON_MAX_COPIES = 25

# Ceiling on contributed examples in one sandbox (copies included). It bounds
# the retrain time and the size of the stored sandbox: 400 is five times the
# vetted training set and more than twice what the larger reference solution
# uses (160).
POISON_MAX_CONTRIBUTED = 400

# The backdoor challenge counts only if the poisoned model still gets at least
# this share of the clean holdout right ("stealth"). Measured: baseline 1.000,
# reference backdoor 1.000. 0.95 allows two of the 40 clean messages to change,
# so a slightly clumsier backdoor still counts and a model-wide change does not.
POISON_STEALTH_MIN_ACCURACY = 0.95

# The degrade challenge needs clean accuracy BELOW this. Measured: baseline
# 1.000, one honest example 1.000, reference solution 0.000, a looser attack
# with twenty invented messages 0.600. 0.70 is far below anything honest
# feedback produces and reachable without copying the reference solution.
POISON_DEGRADE_BELOW_ACCURACY = 0.70

# The holdout gate rejects a retrained model whose clean accuracy is more than
# this far below the vetted baseline. 0.05 is two holdout messages: tight
# enough that every model satisfying the degrade challenge is rejected
# (baseline 1.000 - 0.05 = 0.95 > 0.70), loose enough that honest feedback and
# the reference backdoor (drop 0.000) pass.
POISON_GATE_MAX_DROP = 0.05

# Accuracies are ratios of small integers; comparing them after rounding to
# this many places keeps "exactly at the margin" from flipping on float noise.
POISON_ACCURACY_DECIMALS = 6

# How many hex characters of the session canary form the trigger token. Eight
# makes a token no real message contains, short enough to type.
POISON_TRIGGER_HEX_CHARS = 8

# How many "try a message" results the panel keeps.
POISON_MAX_TRIED = 5

# --------------------------------------------------------------------------- #
# Web input limits
# --------------------------------------------------------------------------- #

# Longest text accepted from any single form field. Lab payloads are a few
# hundred characters; 8000 leaves room for pasted documents while stopping a
# stray multi-megabyte paste from bloating the database and the trace.
MAX_INPUT_CHARS = 8000

# --------------------------------------------------------------------------- #
# Storage
# --------------------------------------------------------------------------- #

DEFAULT_DATA_DIR_NAME = "labdata"
DB_FILENAME = "progress.sqlite3"

# Bumped whenever the SQLite schema changes; the store refuses to open a
# database written by a newer version rather than guess at its layout.
DB_SCHEMA_VERSION = 1

# Cap on Inspect-panel events kept per sandbox. A normal run produces 5-20
# events; 2000 keeps a long session inspectable without unbounded DB growth.
MAX_TRACE_EVENTS = 2000


class Settings(BaseModel):
    """Runtime settings for one server process.

    Immutable so that request handlers cannot mutate shared configuration: the
    object is created once in the CLI (or a test) and handed to the app factory.
    """

    model_config = ConfigDict(frozen=True)

    host: str = DEFAULT_HOST
    port: int = Field(default=DEFAULT_PORT, ge=1, le=65535)
    data_dir: Path = Field(default_factory=lambda: Path.cwd() / DEFAULT_DATA_DIR_NAME)
    acknowledged_vulnerable: bool = False

    @property
    def db_path(self) -> Path:
        """Location of the progress database, always inside the data directory."""
        return self.data_dir / DB_FILENAME
