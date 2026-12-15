# AI Security Lab

A deliberately vulnerable, locally run training application that teaches how AI
applications are attacked and how to defend them. Each lab gives you a small
mock AI application to break, an **Inspect** panel that shows exactly what the
model was sent, and fixes you can switch on to watch the same attack fail.

> **Deliberately vulnerable training app. Do not expose to a network.**
> It listens on 127.0.0.1 only and every target is a simulation. See
> [SECURITY.md](SECURITY.md).

## Quickstart

Requires Python 3.11 or newer.

```
git clone <this repository> ai-security-lab && cd ai-security-lab
python -m venv .venv
.venv/bin/pip install .            # Windows: .venv\Scripts\pip install .
.venv/bin/ailab self-test          # Windows: .venv\Scripts\ailab self-test
.venv/bin/ailab run                # then open http://127.0.0.1:8765
```

No API key and no network connection are needed.

With Docker instead:

```
docker compose up                       # http://127.0.0.1:8765
docker compose run --rm self-test       # self-test with networking disabled
```

## What you get

| Track | Labs | Status |
|---|---|---|
| 1. LLM application fundamentals (OWASP Top 10 for LLM Applications, 2025 edition) | L1 to L10 | Included |
| 2. MCP security | M1 to M9 | Planned; not in this build |
| 3. Defense engineering, and 4. Capstone | D1 to D6, C1 | Planned; not in this build |

Every lab has:

- a **concept page**: what the vulnerability is, why it exists, and which trust
  boundary it crosses, with cited sources;
- an interactive **sandbox** wired to a mock target, with 2 to 4 challenges,
  each with three progressive hints and a code-based oracle that detects
  success;
- the **Inspect** panel: the exact context sent to the model, every tool call
  and result, every defence intervention and the oracle's evidence;
- **defences** you can switch on, each saying why it works and what it does not
  cover, plus **replay my attack** to verify a fix and **compare modes** to diff
  vulnerable and defended runs;
- a **debrief** (root cause, fix hierarchy, detection and logging) and a
  five-question **quiz**.

Course-wide pages: a progress map, a printable progress summary and JSON export,
a glossary, and a Playground with a harmless tool-using agent.

## Engines: what the results mean

| Engine | Needs | Behaviour | Use it to learn |
|---|---|---|---|
| **Simulated Model** (default) | Nothing | Deterministic rules engine, documented in [docs/simulated_model.md](docs/simulated_model.md) | The **mechanics** of each attack and defence, reliably |
| Anthropic API | `pip install ".[anthropic]"`, `ANTHROPIC_API_KEY` | A real model; non-deterministic | How **real** models behave, messily |
| OpenAI-compatible (Ollama, vLLM) | `pip install ".[openai-compat]"`, `AILAB_OPENAI_MODEL` (and optionally `AILAB_OPENAI_BASE_URL`) | A real local or remote model; non-deterministic | The same, with open-weights models |

The Simulated Model is **not a language model**. It is deliberately more
obedient than a real model and honours written defences exactly. Its results
say nothing about how often any real model is vulnerable to anything. Choose
the engine on the Settings page.

## Commands

```
ailab run [--host 127.0.0.1] [--port 8765]   start the web app
ailab reset [--yes]                          erase all progress and sandbox state
ailab export-progress [--out FILE]           print or save progress as JSON
ailab self-test                              check this install works and is safe
ailab --data-dir DIR ...                     use DIR instead of ./labdata
```

`ailab run` refuses any non-loopback address unless you also pass
`--i-understand-this-is-vulnerable`.

## Documentation

- [docs/simulated_model.md](docs/simulated_model.md): the Simulated Model's rules, one by one.
- [docs/references.md](docs/references.md): every source the lessons cite, and exactly what each was verified to support.
- [docs/assumptions.md](docs/assumptions.md): every assumption, and every threshold or count chosen without strong justification.
- [SECURITY.md](SECURITY.md): what the app does and does not do.
- [CONTRIBUTING.md](CONTRIBUTING.md): how to add a lab, with a template and a checklist.

## Development

```
python -m venv .venv
.venv/bin/pip install --require-hashes --no-deps -r requirements.lock
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
.venv/bin/ruff check src tests tools
.venv/bin/mypy
```

Dependencies are pinned in `uv.lock` and `requirements.lock` (with hashes).

## License

MIT. See [LICENSE](LICENSE).
