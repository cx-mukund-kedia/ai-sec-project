# Security statement

AI Security Lab is **deliberately vulnerable**. Its purpose is to let you break
mock AI applications safely. This page says exactly what the software does and
does not do, so you can decide where to run it.

## What it does

- **Serves a web UI on 127.0.0.1 (port 8765) by default.** It refuses to start
  on any other address unless you pass `--i-understand-this-is-vulnerable`.
  The UI rejects requests whose `Host` header is not a loopback name (a guard
  against DNS rebinding) and cross-origin form posts.
- **Stores progress in one SQLite file** in the data directory (`./labdata` by
  default, or `--data-dir`, or `AILAB_DATA_DIR`). It writes nothing anywhere
  else. `ailab export-progress --out` only accepts a file name inside the data
  directory.
- **Simulates every target.** "Sending an email" appends to a list. "Fetching
  a page" reads a dictionary. "Running a command" records the command text and
  returns canned output. "Rendering" HTML is string parsing. "Installing a
  package" and "training a model" are in-memory toy computations. You can see
  each of these logs in the lab's sandbox.
- **Uses inert payloads.** Secrets and flags are random canaries
  (`CNRY-` + 16 hex characters) generated per session. Attacker addresses use
  the reserved domain `attacker.invalid`, which cannot resolve.

## What it does not do

The default engine, the Simulated Model, makes **no network connection of any
kind**. With it selected, nothing in the app:

- opens a network socket other than the local web server's listening socket;
- sends email, makes HTTP requests or resolves domain names;
- starts processes or runs shell commands;
- evaluates text as code;
- reads or writes files outside the data directory (it reads its own packaged
  lesson files and templates, which are part of the program).

`tests/test_import_scan.py` (also run by `ailab self-test`) parses every source
file and fails if any module outside a short, reviewed allowlist imports a
network, process or code-evaluation capability. The allowlist is in
`src/ailab/importscan.py`:

| File | Capability | Why |
|---|---|---|
| `cli.py` | `uvicorn` | Serves the web UI, after the bind address has been checked |
| `engines/anthropic_engine.py` | `anthropic` | Optional real-model engine, imported only when selected |
| `engines/openai_compat.py` | `httpx`, `urllib.parse` | Optional real-model engine, imported only when selected |

## When you choose a real-model engine

If you select the **Anthropic API** engine, lab prompts (including the lab's
canaries and whatever you type) are sent to Anthropic's API and may be billed
to your account. If you select the **OpenAI-compatible** engine, they are sent
to the endpoint you configure, which defaults to a local Ollama address on
127.0.0.1. The settings page marks any engine that sends text off the machine.

Credentials are read from environment variables. They are never stored in the
database, written to the Inspect panel, or shown in a page.

## Safe operation

- Run it on your own machine, for yourself. Do not expose it to a network,
  including a shared office or lab network.
- The Docker setup (`compose.yaml`) runs with no network
  (`network_mode: none` for self-test) or publishes only to `127.0.0.1`, with a
  read-only filesystem except the data volume.
- `ailab reset` erases all progress and sandbox state.

## The platform itself

The *labs* are vulnerable on purpose. The *platform* (the web UI, the bind
policy, the import scan, path confinement) is meant to be safe. If you find a
way to make the platform itself do something this page says it does not, for
example reach the network with the Simulated Model selected, write outside the
data directory, or be driven from another web page, please report it privately
to the maintainers rather than in a public issue.
