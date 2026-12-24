# Architecture

The harness stands between you, the AI and your project. The AI only receives and returns text, or reads files. The harness alone writes.

![The conversation starts up to three threads that work at the same time. Only your approval writes to the project. Every part updates the state.](architecture.svg)

The orange path is the only one that changes a file of your project. It starts with your command, never with a reply.

| Part | In `agent.py` | Role |
| --- | --- | --- |
| State | `held`, `load`, `save`, `add` | One file. A part locks it, reads it fresh, changes it and writes it whole. |
| Adapters | `claude`, `codex` | A prompt in; a text, a session and a number of reads out. A third AI needs one more function. |
| Conversation | `turn`, `news`, `standing` | Sends how things are now, and the part of the log that this AI has not read. |
| Blocks | `settle`, `act` | Finds the requests in a reply, checks them and carries out each one once. |
| Threads | `queue`, `launch`, `work` | A process and a session each. Three at once, the others wait. |
| Approval | `approve` | Applies one change that waits. |
| Heartbeat | `beat`, `wake` | Reads the evidence of each goal, and starts a thread only when one is missed. |

## Why the conversation never waits for a thread

No AI is called while the state is locked. A turn or a thread takes the lock to read what it needs, frees it, works for as long as it must, then takes it again to add its result. Turns wait for each other, so that the conversation stays in order. Threads do not.

The process of a thread holds a second lock until it ends. If that lock is free while the state says "running", the process died, and the harness says so.
