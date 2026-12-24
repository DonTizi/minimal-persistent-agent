# Architecture

The harness stands between you, the AI and your project. The AI only receives and returns text, or reads files. The harness alone writes.

![The parts of the harness, between you, the AI and your project](architecture.svg)

The orange path is the only one that changes a file of your project. It starts with your command, never with a reply.

| Part | In `agent.py` | Role |
| --- | --- | --- |
| State | `load`, `save`, `add` | One file, written whole. Every part records what it does there. |
| Adapters | `claude`, `codex` | A prompt in; a text, a session and a number of reads out. A third AI needs one more function. |
| Turn | `turn`, `ask`, `standing` | Sends how things are now, and the part of the log that this AI has not read. |
| Blocks | `settle`, `act` | Finds the requests in a reply, checks them and carries out each one once. |
| Thread | `thread` | A session of its own, which only reads. |
| Approval | `approve` | Applies one change that waits. |
| Heartbeat | `beat`, `wake` | Reads the evidence of each goal, and starts a thread only when one is missed. |
