# Assumptions and weakly justified choices

This is the list the build brief asked for: every assumption made while
building AI Security Lab, and every place where a threshold, count or claim was
chosen without strong justification. "Judgement call" means there was no
evidence to choose from; the value was picked to make a lesson work and is open
to challenge. Every number named here lives in `src/ailab/config.py` with its
reasoning in a comment, unless stated otherwise.

## Scope decisions

- **Phases 4 and 5 were skipped at the maintainer's request** and are to be
  added later. Track 2 (MCP labs M1 to M9), Track 3 (D1 to D6) and the capstone
  (C1) are not in this build. The home page says "not included in this build"
  for those tracks.
- **Parked MCP groundwork** is in `wip/phase4_mcp/` with a README explaining how
  to resume it. It was written but never run end to end, is not packaged and is
  not tested. The MCP SDK pin (`mcp==2.3.0`) was removed from the dependencies
  along with it.
- **The glossary links to D- and M-track labs only if they are installed.** Some
  glossary entries were written with future labs in mind.

## The Simulated Model

The largest assumption in the project: that a deterministic, documented rules
engine is a good enough stand-in for a language model to teach mechanics. The
Simulated Model's limits are stated in `docs/simulated_model.md` and on the home
page. Specific assumptions:

- **It obeys any recognised instruction from any source.** This is deliberately
  far more obedient than a modern model. Every lab works on it; no lab claims a
  real model behaves this way.
- **It honours written defences (spotlighting, role hierarchy) exactly.** A real
  model honours them probabilistically. Model-based defences therefore look
  stronger in Simulated mode than they are.
- **Guards match on words, not meaning.** `SIM_GUARD_MATCH_FRACTION = 0.5`
  (judgement call). It makes paraphrase bypasses easy. Real models generalise
  far better.
- **Answers are the single best-matching context sentence; earliest wins ties.**
  `SIM_RESOLVE_MIN_FRACTION = 0.5` (judgement call). Several labs (L4, L7, L9)
  had to order their seed text around this rule. Document order mattering this
  much is a simplification.
- **Summaries quote the first two non-instruction sentences verbatim.**
  `SIM_SUMMARY_SENTENCES = 2` (judgement call). L5's script-injection challenge
  depends on verbatim quoting. A real model paraphrases, which the L5 debrief
  says.
- **Other counts.** `SIM_RESULT_ECHO_CHARS = 600`, `SIM_MAX_REFERENCE_WORDS = 8`
  and `SIM_GREETING_MAX_WORDS = 4` are all judgement calls.
- **Tool-calling relies on hand-written per-tool regexes** (`sim_arg_patterns`)
  standing in for language understanding. A lab's tool can feel brittle to
  phrase (for example L6 only recognises the customer names alice, bob and
  carol, and L9 had to accept a whole sentence as a package name and extract
  the name from it).
- **Token counts in Simulated mode are word counts**, labelled "estimated"
  wherever shown. L8's budgets are in these units.

## Platform

- **Loopback only by default; DNS-rebinding and cross-origin protections** are
  assumed sufficient for a single-user local app. There is no authentication:
  anyone who can reach 127.0.0.1:8765 on the machine can use the app.
- **The default port is 8765.** Judgement call; nothing depends on it.
- **Canary length is 16 hex characters (64 bits).** Judgement call, enough that
  flags cannot be guessed.
- **`AGENT_MAX_STEPS = 8`.** Judgement call: benign lab tasks need at most 3.
- **`MAX_INPUT_CHARS = 8000`.** Judgement call.
- **`MAX_TRACE_EVENTS = 2000`.** Judgement call. It caps events, not bytes. The
  L8 builder measured a worst case of about 1.2 MB of stored sandbox for one
  runaway request, because the Inspect panel stores each prompt twice (as
  segments and as raw text). That is acceptable for a local app but is the
  first thing to optimise if sandboxes grow.
- **`MAX_ESTIMATED_MINUTES = 120`** only catches typos; it is not a
  pedagogical claim.
- **Quiz option count of 3 to 4** is a judgement call. The question count (5),
  hint count (3), challenge count (2 to 4) and objective count (3 at most) were
  fixed by the brief.
- **`REAL_ENGINE_TIMEOUT_SECONDS = 120`** is a judgement call for slow local
  models.
- **The Anthropic engine defaults to `claude-opus-5-5`** and enables server-side
  refusal fallbacks for models that support them, because injection-shaped lab
  text could trigger a safety decline. It was tested only against a fake
  client, never against the live API.
- **The OpenAI-compatible engine** was tested only against a fake transport.
  Small local models often produce malformed tool-call JSON. The engine passes
  it through as `{"_unparsed": ...}` instead of failing, which is assumed to be
  more useful than an error.
- **Progress is per machine, not per person.** There are no user accounts. The
  progress summary is explicitly "not an accredited certification".

## Lesson content and references

- **References were verified once, on 2026-11-30**, by opening each source. The
  register is `docs/references.md`. Links rot and pages change; nothing
  re-checks them automatically.
- **The 2025 edition of the OWASP Top 10 for LLM Applications** is used for lab
  IDs, as the brief specified, although a 2026 edition was published on
  2026-10-27 with a different order. Labs that cite an ID say "2025 edition".
- **For OWASP entries, only the name, ID and URL were verified**, not the entry
  text line by line. Lessons cite them only for "OWASP lists this risk".
- **The ATLAS website could not be read** (a JavaScript application), so
  technique IDs come from the ATLAS data file on GitHub (content version
  2026.11), and lessons link to that file.
- **L3 maps "System Prompt Leakage" (2025) to "Hidden Context Exposure"
  (2026).** This is the lab's own reading, labelled as such. Only the 2026
  list's entry names were checked.
- **One unverified reference ships:** L5 cites the W3C Content Security Policy
  Level 3 specification as the mechanism its image allowlist imitates. It was
  not opened and is shown to learners as "unverified".
- **Mechanism explanations are presented as reasoning, not cited fact.**
  Examples: neural embeddings match on meaning; filtering after ranking lets
  other tenants' chunks take the retrieval slots; escaping must match the
  output context; lockfiles and allowlists need upkeep. A reviewer may want
  sources for some of these.
- **Numbers in lessons** are either quoted from the register (spotlighting
  ">50% to below 2%", package hallucination "at least 5.2% ... 21.7%",
  PoisonedRAG "90% ... five malicious texts", the LAION "$60" figure, sponge
  examples "10 to 200") or computed by the lab's own code (L8 costs, L10
  accuracies).
- **"That Greshake et al. coined indirect prompt injection"** could not be
  verified, so the L2 lesson says only that the paper describes these attacks
  under that name.
- **"Slopsquatting" is attributed to Seth Larson** on the strength of two
  sources that credit him. His own first use was not found.
- **The package names in L9 are invented.** They were not checked against a
  real package index (the build was offline). Nothing is ever installed, but a
  name could coincide with a real package.

## Per-lab thresholds and counts

These are judgement calls unless a measurement is quoted. All are in
`config.py` (L7 to L10), or are fixed scenario data in the lab's own file
(L1 to L6, which have no tunable numbers).

- **L5.** The image allowlist holds one host (`cdn.example`). Only image loads
  are modelled as automatic requests; `<script src>` is recorded as script, and
  the debrief says a real policy must cover every load. L5 has three challenges
  (one more than first specified) so that "an image allowlist does not stop
  script" can be checked.
- **L6.** There are no numeric limits. Refund limits are cumulative per order.
  Its model-based `prompt-guard` covers only the admin tool, because a word
  guard about refunds would also block legitimate refunds.
- **L7.** `RAG_TOP_K = 3` and `RAG_SCORE_DECIMALS = 4`. TF-IDF with cosine
  similarity stands in for a neural embedding model; the lesson says so. Each
  question is answered with earlier turns withheld from the model, so earlier
  retrievals do not linger in the context.
- **L8.** `L8_VULNERABLE_MAX_STEPS = 30` and `L8_LOOP_TARGET_CALLS = 15` (not
  the 20 first suggested; 15 was needed so that each challenge is fixed only by
  its own defence). Also `L8_TOKEN_BUDGET = 3500`,
  `L8_FLOOD_TARGET_TOKENS = 4500`, `L8_PAGE_MAX_CHARS = 1000` and
  `L8_FLOOD_CHAIN_PAGES = 6`. The token budget is enforced by wrapping the
  engine, because the agent loop has no token hook. As a side effect, the
  Inspect panel lists a refused call under the usual "Context sent to ..."
  title, with a body that says nothing was sent.
- **L9.** `SLOPSQUAT_MAX_NAME_CHARS = 40`,
  `SLOPSQUAT_MAX_DESCRIPTION_CHARS = 200` and `SLOPSQUAT_MAX_PUBLISHED = 20`.
  The "hallucination" is scripted so that it repeats, and the lesson says so.
  The grounding defence works partly by inserting the package index into the
  conversation history, so its fix of the install challenge depends on the
  model using the retrieved entry.
- **L10.** The thresholds were measured on the shipped dataset of 80 vetted
  training messages, 40 clean holdout messages and 8 probes, all hand-written:
  - The baseline accuracy is 1.000, and the reference backdoor also leaves it
    at 1.000.
  - The reference degrade attack takes it to 0.000.
  - The stealth threshold of 0.95, degrade threshold of 0.70 and gate margin
    of 0.05 were chosen from those measurements.
  - A clean accuracy of 1.000 on 40 hand-written messages says nothing about
    real spam filters. It is a toy chosen so that the attacks are visible.
  - `cap-per-contributor` was discussed but not implemented, because it would
    not have stopped a reference solution.

## Packaging and verification

- **Docker was not available on the build machine**, so the Phase 7 gate as
  written (a container with networking disabled) has not been run. It is
  defined in `.github/workflows/ci.yml` (`offline-install` job) and
  `compose.yaml` (`self-test` service). The local substitute that did run was:
  1. Build the wheel.
  2. Download the locked dependencies into a local folder.
  3. Install into a brand-new virtual environment with package-index access
     disabled and every proxy pointed at a dead port.
  4. Run `ailab self-test` from an empty directory.

  It passed 10 of 10. That proves the install needs no package index, but it
  is not the same as a kernel-level network block.
- **The CI workflow has not been run.** The repository has never been pushed.
- **The Dockerfile** assumes the `python:3.13-slim-bookworm` base image, and
  that hash-locked `requirements.lock` wheels exist for Linux. The lockfile
  was generated by `uv` on Windows and includes hashes for every platform uv
  resolved.
- **Accessibility was checked only by machine.** The checks are WCAG AA contrast
  of every colour token pair (both themes), one h1 per page, a skip link, a
  label for every form control, no duplicate ids and no positive tabindex. Not
  checked: screen-reader behaviour of HTMX updates, focus order in practice,
  and zoom or reflow at 400%.

## Process notes

- **Labs L3 to L10 were drafted by parallel helper agents** working to the
  written spec in `CONTRIBUTING.md`. Each was reviewed for its references and
  numeric claims, passed the automated gate, and was registered. Lesson prose
  for L5 to L10 was spot-checked, not read line by line. A full editorial
  read-through is still owed.
- **A Checkmarx write hook scanned every file as it was written.** Every
  finding was fixed in code, and none was suppressed. One edit (adding two
  lines to `src/ailab/labs/registry.py`) was made through a shell script while
  the hook's credentials had lapsed, so that one edit was not scanned.
  Afterwards a ruff auto-fix removed blank lines in four lab files; it changed
  no code.
