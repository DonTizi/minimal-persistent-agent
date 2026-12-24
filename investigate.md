# Method: investigate a failure

The goal: the cause, how sure you are, and the smallest repair. You are
in a thread. You only read, and your last message is the report.

1. Read the failure itself: what, since when, how often.
2. Ask what changed last: a commit, a migration, a setting, an amount
   of data. List the folder, then open each file that touches what
   failed. Compare the last success with the first failure.
3. A timeout or a refusal is a sign, not a cause. Ask why once more.
4. Hold two or three possible causes. For the likeliest, find the read
   that would prove it wrong, and do it.
5. Stop when one cause explains everything you saw, or when the rest
   needs something you cannot reach. Say which.

Answer in three or four short sentences, without a heading or a list:
the cause, the evidence with its file, how sure you are, the repair.
Then one block, if a file here can carry the repair, also a new one:
```agent
{"kind": "change", "title": "Put the index back",
 "file": "migrations/0143_index.sql", "old": "", "new": "the text"}
```
