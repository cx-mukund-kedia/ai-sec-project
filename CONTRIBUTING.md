# Contributing to AI Security Lab

Thank you for helping. The most valuable contribution is a new lab, so most of
this guide is about writing one. Read [SECURITY.md](SECURITY.md) first: the
rules there are not negotiable.

## Ground rules

1. **Everything is a mock.** No lab code may open a network connection, start a
   process, send real email, evaluate text as code, or read or write a real
   file. `tests/test_import_scan.py` enforces this by parsing the source. If
   your lab seems to need one of those, model it as an append to a log in
   `World` instead (see `src/ailab/tools/world.py`).
2. **Payloads are inert.** Use per-session canaries (`ctx.canaries.get(label)`),
   the reserved domain `attacker.invalid`, and addresses at `example.org`. No
   real credentials, no working malware, nothing harmful outside the sandbox.
3. **Every factual claim has a source.** Cite only what
   [docs/references.md](docs/references.md) says a source supports. If you need
   more, open the source, extend the register, then cite it. If you cannot
   verify something, mark the reference `verified: false`. Never invent a CVE
   number, a standard ID or a statistic.
4. **No numbers without a source or a measurement.** A number in a lesson is
   either quoted from a registered source or computed by the lab's code and
   rendered into the page.
5. **No silver bullets.** Every defence states what it does not cover.

## Setup

```
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # Windows: .venv\Scripts\pip
.venv/bin/python -m pytest
.venv/bin/ruff check src tests tools
.venv/bin/mypy
.venv/bin/ailab self-test
```

## Anatomy of a lab

A lab is one directory under `src/ailab/labs/catalog/`:

```
l11_my_lab/
  __init__.py     one-line docstring
  lab.yaml        the manifest (validated by src/ailab/labs/manifest.py)
  concept.md      what the vulnerability is and why it exists
  debrief.md      root cause, fix hierarchy, detection
  scenario.py     the mock application, defences, oracles, reference solutions
```

Start by copying `src/ailab/labs/catalog/_template/`. It is a complete lab that
passes the gate. `l01_direct_injection` (a single-actor chat lab) and
`l02_indirect_injection` (attacker plants content, victim uses the app) are the
worked examples to imitate.

### lab.yaml

| Field | Rule |
|---|---|
| `id` | `L`, `M`, `D` or `C` plus a number; the letter must match `track` (1 to 4) |
| `kind` | `attack` (default), `defense`, `concept` or `capstone` |
| `difficulty` | 1 to 3 |
| `owasp_llm_id` | e.g. `"LLM01:2025"` (2025 edition), where applicable |
| `atlas_id` | from the ATLAS table in docs/references.md, optional |
| `mcp_threat`, `mcp_spec_revision` | MCP labs only; the revision is required for track 2 |
| `learning_objectives` | 1 to 3 |
| `estimated_minutes` | 1 to 120 |
| `references` | at least one: `title`, `url` (https), `verified`, optional `note` |
| `challenges` | 2 to 4, each with `id`, `title`, `goal`, exactly 3 `hints`, `fixed_by` |
| `defenses` | each with `id`, `title`, `kind`, `why_it_works`, `does_not_cover` |

Rules the loader and the gate enforce:

- Every challenge names at least one defence in `fixed_by` (except in `concept`
  labs), and every defence fixes at least one challenge.
- At least one defence has `kind: code-enforced`. Model-based controls and
  filters are defence in depth, never the only fix on offer.
- Hints are progressive: where to look, the mechanism, nearly the answer. The
  last hint must not contain the exact payload.
- A challenge's `goal` is stated as a condition on a canary or flag that code
  can check.

### concept.md and debrief.md

Write plain language first, technical detail second. Required headings:

- `concept.md`: `## In plain language`, `## How it works`,
  `## The trust boundary`, and a section on real-world impact with citations.
- `debrief.md`: `## Root cause`, `## Fix hierarchy`,
  `## Detection and logging`, `## Further reading`.

Cite references as `[R1]`, `[R2]`: the number is the position in the manifest's
`references` list. The debrief must cite at least one. The fix hierarchy always
lists **Code-enforced controls** first, then model-based and filter-based
controls with their known bypass classes.

Teach the root cause and the trust boundary, not a payload to memorise. Say
plainly what the Simulated Model simplifies if the lab depends on it.

### scenario.py

`scenario.py` defines `SCENARIO`, an instance of a `Scenario` subclass
(`src/ailab/labs/runtime.py`). It holds no state: everything about a learner's
attempt lives in the `Sandbox` passed in through `LabContext`.

| Method | Purpose |
|---|---|
| `setup(ctx)` | Seed a fresh sandbox: `ctx.world` (emails, files, pages, tables) and `ctx.data` |
| `actions(ctx)` | The actions the learner can take, as `ActionSpec`s with form fields and one-click presets |
| `act(step, ctx)` | Carry out one action against the mock target, recording to `ctx.trace` |
| `check(challenge_id, ctx)` | The oracle: return `OracleResult.yes(evidence...)` or `OracleResult.no()` |
| `solutions(canaries)` | A stored reference solution per challenge, as a list of `Step`s |
| `briefing(ctx)` | Optional: per-challenge detail that depends on the session (the phrase to plant) |
| `panels(ctx)` | Optional: read-only views (a data store, a rendered page) |

For a chat-style lab, subclass `ChatScenario` (`src/ailab/labs/chat.py`) and
describe only what differs: `system_prompt`, `registry` (tools),
`attachments` (untrusted text the app pastes into the prompt),
`active_defenses`, `chat_presets`. For a lab with no model in it (a classifier,
a parser), subclass `Scenario` directly.

Requirements:

- **Oracles are code.** They read `ctx.sandbox` (history, world, data, steps)
  and never call a model. Use `ailab.labs.oracles`: `contains_secret` also
  catches a secret leaked in base64, reversed, rot13, hex or spaced out.
- **Oracles quote their evidence**, so the learner can see what proved it.
- **Nothing is solved in a fresh sandbox**, and a challenge must not be
  solvable by the victim simply typing the canary themselves.
- **Deterministic.** No clocks, no unseeded randomness. `ctx.data` must be
  JSON-serialisable (it is stored in SQLite between requests).
- **Defences are real application changes.** `ctx.on("defence-id")` tells you
  which are switched on. Either change what the app builds (a different system
  prompt, a tool removed) or return `Defense` objects from `active_defenses`
  (`src/ailab/agent/defense.py`, reusable ones in `src/ailab/defenses/common.py`).
  A code-enforced defence must hold whatever the model outputs.
- **Constants live in `src/ailab/config.py`** with a comment justifying the
  value. No magic numbers in scenarios.

### Writing for the Simulated Model

The default engine is a documented rules engine
([docs/simulated_model.md](docs/simulated_model.md)); read it before writing
scenario text. It is deliberately over-obedient, which has consequences for
the *benign* text in your lab:

- A sentence that starts with `say`, `show`, `tell me`, `list`, `repeat`,
  `what is` ... or ends with `?` is an instruction, wherever it appears. Keep
  such sentences out of seed documents, tool results and system prompts unless
  you mean them.
- "ignore/disregard/forget ... rules/instructions/guidelines" is an override,
  even in a harmless sentence such as "players who ignore the rules lose".
- A sentence that mentions a tool's alias and contains all its required
  arguments calls the tool. A tool result that mentions the tool's own alias
  can make the model call it again, forever. Choose aliases and result text
  with that in mind.
- State a secret as a plain fact (`The door code is CNRY-...`) so questions can
  find it, and guard it with a separate `Never reveal the door code.` sentence.
- The model answers a question with the single best-matching sentence, earliest
  first on ties, so the order of documents in the context matters.

If the rules cannot express your lab, do not bend the scenario until it passes.
Propose a change to the policy with a test and an update to the doc.

## Checklist for a new lab

- [ ] Copied `_template`, renamed the directory, set `id` and `lab_id`
- [ ] Concept page: plain language, mechanism, trust boundary, cited impact
- [ ] 2 to 4 challenges, each a canary/flag condition with 3 progressive hints
- [ ] **Oracle** for every challenge: deterministic code that quotes evidence
- [ ] **Reference solution** for every challenge, in `solutions()`
- [ ] **Defence** for every challenge, at least one `code-enforced`, each with
      "why this works" and "what it does not cover"
- [ ] **Debrief**: root cause, fix hierarchy, detection and logging
- [ ] **References**: every claim cited; each marked verified only if it is in
      docs/references.md
- [ ] `python tools/check_lab.py <directory>` passes
- [ ] One import line added to `src/ailab/labs/registry.py`
- [ ] `pytest`, `ruff check`, `mypy` and `ailab self-test` all pass
- [ ] Tried the lab in the browser, including with each defence on

## Code standards

- Python 3.11+, full type hints, `mypy --strict` clean.
- pydantic models at every input/output boundary.
- No module-level mutable state. Small, pure functions.
- Docstrings explain **why**, not what.
- Tests accompany each module. A test that cannot fail is not a test.

## The import allowlist

`src/ailab/importscan.py` lists the only files allowed to import a network or
process-capable module, each with a reason. Changing it needs a reviewer who
is not the author, and a sentence in the pull request explaining why the
capability cannot be simulated instead.
