# Use case: a failure is explained and repaired

**Actor:** the owner of the project.
**Trigger:** the owner asks why something failed.
**Result:** the cause is known, and the repair is in the project because the owner said yes.

![The seventeen steps, from the question to the repair](use-case.svg)

## What can go wrong

| Steps | Failure | Answer of the harness |
| --- | --- | --- |
| 3, 4 | The session of the AI is lost | A new session receives the whole log. |
| 5 | The program stops after a reply | The next command carries out the blocks that were not marked, and no other. |
| 9 | The thread answers without opening a file | It is asked once more. After that, its report is refused. |
| 6 to 9 | The thread is cut | The next command says so in the log. |
| 10 | The change is outside the project | The block is refused. |
| 13, 14 | The file has changed since | Nothing is written. |
| 15, 16 | The program stops between the two | The change is marked as applied but is not written. Ask for it again. |
