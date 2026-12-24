# Minimal persistent agent

One conversation about your software project that survives every restart, shared by two AI tools: Claude Code and Codex. It reads, explains and proposes. Nothing changes without your yes.

About 300 lines of Python, no dependency.

```
 you ──► agent.py ──► Claude Code or Codex
            │                 │
            │   a reply, with blocks: thread, note, goal, change
            │                 │
            ▼◄────────────────┘
   .agent/state.json     the log, the notes, the goals, the changes
```

## Start

You need Python 3 and [Claude Code](https://claude.com/claude-code) or [Codex](https://github.com/openai/codex), installed and signed in.

```sh
git clone https://github.com/DonTizi/minimal-persistent-agent
cd /path/to/your/project

python3 /path/to/minimal-persistent-agent/agent.py say "Why did the export fail?"
```

| Command | What it does |
| --- | --- |
| `say "..."` | Sends a message. Add `--ai codex` to change the AI: it continues from the same log. |
| `approve 1` | Applies change 1. This is the only command that writes to your project. |
| `beat` | Checks the goals with code, and starts a model only when one is missed. Call it from cron. |

The state is kept in `.agent/` in your project. Add that folder to your `.gitignore`.

## How it works

- **The log belongs to the harness.** A session receives only what it has not read, so an AI can be resumed, lost or replaced.
- **A thread only reads.** It works in a session of its own and returns one report. A report made without opening a file is refused.
- **A change waits.** It becomes a numbered card, and is applied only if the file has not changed since.
- **A block is carried out once**, even after a crash.
- **The heartbeat is code.** It starts a model at most four times a day.

## The notebook

[`minimal-agent.ipynb`](minimal-agent.ipynb) explains each part and shows the outputs of one real run on an invented project.

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
jupyter lab minimal-agent.ipynb
```

## On your phone

`phone.py` shows the conversation on a page that listens only on your machine. [Tailscale](https://tailscale.com) makes it reachable from your phone, and only your login is accepted.

```sh
# from your project
OWNER=you@example.com python3 /path/to/minimal-persistent-agent/phone.py
tailscale serve --bg 8765
```

Do not use Tailscale Funnel: it opens the page to the whole internet.

## Tests

```sh
python3 -m unittest
```

19 tests, without an AI or an account.

## Limits

- Tested on macOS with Python 3.14. It does not run on Windows. The path through Tailscale follows its documentation and was not tested.
- Your messages and the files that a thread reads are sent to the AI tool you choose.
- It waits for the complete reply, runs one thread at a time, and only edits files. It runs no command to repair something.
- It is a program to learn from, not a product.
