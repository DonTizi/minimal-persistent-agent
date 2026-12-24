# Minimal persistent agent

One conversation about your software project that survives every restart, shared by two AI tools: Claude Code and Codex. Threads work beside it, at the same time, while you go on talking. Nothing changes in your project without your yes.

About 400 lines of Python, no dependency.

![The conversation starts up to three threads that work at the same time. Only your approval writes to the project. Every part updates the state.](docs/architecture.svg)

## Start

You need Python 3 and [Claude Code](https://claude.com/claude-code) or [Codex](https://github.com/openai/codex), installed and signed in.

```sh
git clone https://github.com/DonTizi/minimal-persistent-agent
cd /path/to/your/project

python3 /path/to/minimal-persistent-agent/agent.py say "Why did the export fail?"
```

| Command | What it does |
| --- | --- |
| `say "..."` | Sends a message and shows the reply. Add `--ai codex` to change the AI: it continues from the same log. |
| `read` | Shows the reports that arrived, and which threads are at work. |
| `approve 1` | Applies change 1. This is the only command that writes to your project. |
| `beat` | Checks the goals with code, and starts a model only when one is missed. Call it from cron. |

The state is kept in `.agent/` in your project. Add that folder to your `.gitignore`.

## Step by step

Two failures, one conversation. The orange bars are the threads at work. On the right, what each step changes in the state.

![Two threads work at the same time while the owner goes on talking, then two changes wait for the owner's yes](docs/use-case.svg)

- **The conversation stays free.** Each thread is a process with its own AI session. Three work at once, and a fourth waits for a place.
- **A thread only reads.** It returns one report. A report made without opening a file is refused.
- **A change waits.** It becomes a numbered card, and is applied only if the file has not changed since.
- **The state is one file.** It is locked for each change, and never while an AI works. An AI can therefore be resumed, lost or replaced.
- **A block is carried out once**, even after a crash. A thread that died is reported.
- **The heartbeat is code.** It starts at most four threads a day.

More: [the parts](docs/architecture.md), [the use case and what can go wrong](docs/use-case.md).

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

24 tests, without an AI or an account. One starts real processes and checks that they overlap.

## Limits

- Tested on macOS with Python 3.14. It does not run on Windows. The path through Tailscale follows its documentation and was not tested.
- Your messages and the files that a thread reads are sent to the AI tool you choose.
- It waits for the complete reply, and only edits files. It runs no command to repair something.
- The models make mistakes that the code cannot see. In our runs, Codex sometimes left out a note, and twice proposed to allow a wrong e-mail address instead of correcting it. Read a change before you approve it.
- It is a program to learn from, not a product.

## License

[Apache 2.0](LICENSE)
