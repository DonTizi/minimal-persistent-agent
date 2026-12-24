# Use case: two failures are explained and repaired at the same time

- **Actor:** the owner of the project.
- **Trigger:** the owner reports two failures in one message.
- **Result:** both causes are known, and both repairs are in the project because the owner said yes.

![Two threads work at the same time while the owner goes on talking, then two changes wait for the owner's yes](use-case.svg)

## The state at the end

| Field | Before | After |
| --- | --- | --- |
| `log` | empty | every message, reply and report, in order |
| `sessions` | empty | one per AI, with what it has read |
| `threads` | empty | A done, B done |
| `cards` | empty | 1 applied, 2 applied |
| `notes` | empty | "be brief" |
| `goals` | empty | one active, checked by the heartbeat |

Two more fields serve the harness: `ledger`, the blocks already carried out, and `runs`, the budget of the day. The [notebook](../minimal-agent.ipynb) prints the complete file after a real run.

## What can go wrong

| Steps | Failure | Answer of the harness |
| --- | --- | --- |
| 2, 9, 19 | The session of the AI is lost | A new session receives the whole log. |
| 3 | The program stops after a reply | The next command carries out the blocks that were not marked, and no other. |
| 3 | The reply says that a thread started, without a block | Nothing starts. The next prompt lists the threads really at work. |
| 6, 7 | A thread dies | Its lock is free: the next command says that it was cut. |
| 9, 10 | A report arrives during a turn | It stays unread for this AI, and is sent with the next message. |
| 12, 13 | A thread answers without opening a file | It is asked once more. After that, its report is refused. |
| 12, 13 | A change is outside the project | The block is refused. |
| 16 | A file has changed since | Nothing is written. |
| 16, 17 | The program stops between the two | The change is marked as applied but is not written. Ask for it again. |
