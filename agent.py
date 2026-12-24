"""A minimal persistent agent: one conversation, two AI tools.

  python3 agent.py say "Why did the export fail?" [--ai codex]
  python3 agent.py approve 1
  python3 agent.py beat

Run it from the folder of a project, with Claude Code or Codex installed
and signed in. Tested on macOS with Python 3.14. The state is in .agent/state.json.
"""
import argparse, fcntl, json, os, re, subprocess, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = Path.cwd().resolve()
STATE = PROJECT / ".agent/state.json"
SYSTEM = (HERE / "system.md").read_text()
METHOD = (HERE / "investigate.md").read_text()
DAY = 86400
RUNS_A_DAY = 4


# ---- The state: one file, written whole ----

def load():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"log": [], "sessions": {}, "ledger": [], "notes": [],
            "cards": [], "goals": [], "runs": [], "open": None}


def save(state):
    draft = STATE.with_suffix(".new")
    draft.write_text(json.dumps(state, indent=1, ensure_ascii=False))
    os.replace(draft, STATE)         # never a half-written file


def add(state, who, text):
    state["log"].append({"who": who, "text": text})
    save(state)
    if who != "owner":
        print(f"[{who}] {text}\n", flush=True)


# ---- The adapters: a prompt in; a text, a session and a count out ----

def run(command, prompt):
    try:
        done = subprocess.run(command, input=prompt, text=True,
                              cwd=PROJECT, capture_output=True,
                              timeout=900)
    except subprocess.TimeoutExpired:
        raise RuntimeError("no answer within 15 minutes") from None
    if done.returncode:
        raise RuntimeError((done.stdout or done.stderr)[-500:])
    lines = done.stdout.splitlines()
    return [json.loads(line) for line in lines if line.startswith("{")]


def claude(prompt, session=None, reads=False):
    command = ["claude", "-p", "--output-format", "stream-json",
               "--verbose", "--strict-mcp-config",
               "--setting-sources", "",
               "--append-system-prompt", SYSTEM,
               "--tools", "Read,Grep,Glob" if reads else ""]
    if session:
        command += ["--resume", session]
    events = run(command, prompt)
    used = sum(part["type"] == "tool_use"
               for event in events if event["type"] == "assistant"
               for part in event["message"]["content"])
    end = events[-1]
    if end.get("is_error"):
        raise RuntimeError(end.get("result"))
    return end["result"], end["session_id"], used


def codex(prompt, session=None, reads=False):
    command = ["codex", "exec"] + (["resume", session] if session else [])
    command += ["--json", "--skip-git-repo-check",
                "--ignore-user-config",
                "-c", 'sandbox_mode="read-only"',
                "-c", "developer_instructions=" + json.dumps(SYSTEM),
                "-"]
    text, used = "", 0
    for event in run(command, prompt):
        if event["type"] == "thread.started":
            session = event["thread_id"]
        item = event.get("item", {})
        if event["type"] == "item.completed":
            used += item["type"] == "command_execution"
            if item["type"] == "agent_message":
                text = item["text"]
    return text, session, used


AIS = {"claude": claude, "codex": codex}


# ---- A turn ----

def turn(state, message, ai):
    add(state, "owner", message)
    session = state["sessions"].get(ai)
    try:
        answer = ask(state, ai, session)
    except RuntimeError:
        if not session:
            raise
        answer = ask(state, ai, None)    # the session is lost: a new one
    text, session, _ = answer
    add(state, ai, text)
    # What this session has read. The rest of the log is news to it.
    state["sessions"][ai] = {"id": session, "seen": len(state["log"])}
    save(state)
    settle(state, ai)


def ask(state, ai, session):
    seen = session["seen"] if session else 0
    news = "\n\n".join(f"[{line['who']}] {line['text']}"
                       for line in state["log"][seen:])
    prompt = f"{standing(state)}\n\n# What was said\n\n{news}"
    return AIS[ai](prompt, session and session["id"])


def standing(state):
    """How things are now. It is sent again with every message."""
    waiting = [card["title"] for card in state["cards"]
               if card["status"] == "waiting"]
    goals = [f"{goal['title']}: {goal['status']}" for goal in state["goals"]]
    return ("# Now\n\nYou are in the conversation.\n"
            f"Time: {time.strftime('%A %Y-%m-%d %H:%M')}\n"
            f"Notes: {json.dumps(state['notes'], ensure_ascii=False)}\n"
            f"Changes that wait for a yes: {waiting}\nGoals: {goals}")


# ---- The blocks: what a reply asks for ----

BLOCK = re.compile(r"^```agent\n(.*?)\n```", re.S | re.M)
BARE = re.compile(r'^\{"kind".*\}$', re.M)   # an AI may forget the fence


def settle(state, ai):
    """Carries out each block of the log once, also after a crash."""
    for i, line in enumerate(state["log"]):
        if line["who"] in ("owner", "harness"):
            continue
        text = line["text"]
        for n, found in enumerate(BLOCK.findall(text) or BARE.findall(text)):
            key = f"{i}.{n}"
            if key in state["ledger"]:
                continue
            state["ledger"].append(key)
            save(state)              # before the action, not after
            try:
                act(state, json.loads(found), line["who"], ai)
            except (KeyError, TypeError, ValueError) as error:
                add(state, "harness", f"A block was refused: {error!r}")


def act(state, block, who, ai):
    kind = block["kind"]
    if kind == "thread" and who != "thread":
        thread(state, block["title"], block["prompt"], ai)
    elif kind == "note" and who != "thread":
        remember(state, block["note"], block["quote"])
    elif kind == "change":
        inside(block["file"])
        card = {key: str(block[key])
                for key in ("title", "file", "old", "new")}
        state["cards"].append(card | {"status": "waiting"})
        old, new = (card[key].strip().replace("\n", "\n  " + sign + " ")
                    for key, sign in (("old", "-"), ("new", "+")))
        add(state, "harness", f"Change {len(state['cards'])} waits for "
            f"your yes: {card['title']}\n  {card['file']}\n"
            f"  - {old}\n  + {new}")
    elif kind == "goal" and who != "thread":
        inside(block["file"])
        state["goals"].append({
            "title": block["title"], "file": block["file"],
            "without": block["without"], "days": float(block["days"]),
            "since": None, "checked": time.time(), "status": "active"})
        add(state, "harness", f"Goal set: {block['title']}")
    else:
        raise ValueError(f"{kind} is not allowed here")


def inside(name):
    path = (PROJECT / name).resolve()
    if not path.is_relative_to(PROJECT) or STATE.parent in path.parents:
        raise ValueError("the file is outside the project")
    return path


def remember(state, note, quote):
    said = [line["text"] for line in state["log"] if line["who"] == "owner"]
    if not quote or not any(quote in text for text in said[-3:]):
        raise ValueError("the owner did not say this")
    if len(note) > 400 or re.search(r"sk-|ghp_|AKIA|PRIVATE KEY", note):
        raise ValueError("too long, or it looks like a key")
    state["notes"].append(note)
    add(state, "harness", f"Noted: {note}")


# ---- A thread: a session of its own, which only reads ----

def thread(state, title, matter, ai, alone=False):
    prompt = f"You are in a thread.\n\n{METHOD}\n\n"
    prompt += f"# The matter\n\n{title}\n{matter}\n\n"
    prompt += f"Notes: {json.dumps(state['notes'], ensure_ascii=False)}"
    prompt += ("\n\nOpen the files here yourself, now. If a file can carry "
               "the repair, end with its change block: without it I "
               "cannot say yes.")
    if alone:
        prompt += ("\n\nNobody asked for this right now. If there is "
                   "nothing new to say, answer only [quiet].")
    state["open"] = title
    save(state)
    try:
        text, _, used = AIS[ai](prompt, reads=True)
        if not used:                 # an answer must be earned
            prompt += "\n\nYou answered without opening a file. Read first."
            text, _, used = AIS[ai](prompt, reads=True)
        if not used:
            text = "I could not check this: the AI read nothing."
    except RuntimeError as error:
        text = f"I stopped before the end: {error}"
    state["open"] = None
    if text.strip() == "[quiet]":
        return save(state)
    add(state, "thread", text)


# ---- The owner's yes ----

def approve(state, number):
    cards = dict(enumerate(state["cards"], start=1))
    card = cards.get(number)
    if not card or card["status"] != "waiting":
        raise SystemExit("This change does not wait for a yes.")
    path = inside(card["file"])
    text = path.read_text() if path.exists() else ""
    fits = text.count(card["old"]) == 1 if card["old"] else not text
    if not fits:
        raise SystemExit("The file has changed since. Nothing was done.")
    card["status"] = "applied"
    save(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace(card["old"], card["new"], 1))
    add(state, "harness", f"Applied after the owner's yes: {card['title']}")


# ---- The heartbeat: code first, a model only for a reason ----

def beat(state, ai):
    now = time.time()
    for goal in state["goals"]:
        path = inside(goal["file"])
        if goal["status"] != "active" or not path.exists():
            continue
        if path.stat().st_mtime <= goal["checked"]:
            continue                 # no new evidence: the goal waits
        goal["checked"] = now
        if goal["without"] in path.read_text():
            goal["status"] = "failed"
            add(state, "harness", f"Goal missed: {goal['title']}")
            wake(state, goal, ai, now)
            continue
        goal["since"] = goal["since"] or now
        if now - goal["since"] >= goal["days"] * DAY:
            goal["status"] = "held"
            add(state, "harness", f"Goal reached: {goal['title']}")
    save(state)
    settle(state, ai)


def wake(state, goal, ai, now):
    state["runs"] = [at for at in state["runs"] if now - at < DAY]
    if len(state["runs"]) >= RUNS_A_DAY:
        return add(state, "harness", "The budget of the day is spent.")
    state["runs"].append(now)
    save(state)
    thread(state, goal["title"], f"“{goal['without']}” is in "
           f"{goal['file']}. Find out why.", ai, alone=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("do", choices=["say", "approve", "beat"])
    parser.add_argument("what", nargs="?", default="")
    parser.add_argument("--ai", choices=AIS, default="claude")
    given = parser.parse_args()
    STATE.parent.mkdir(exist_ok=True)
    with open(STATE.parent / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)     # one turn at a time
        state = load()
        if state["open"]:                    # what a crash left undone
            title, state["open"] = state["open"], None
            add(state, "harness", f"“{title}” was cut. Ask again.")
        settle(state, given.ai)
        if given.do == "say":
            turn(state, given.what, given.ai)
        elif given.do == "approve":
            approve(state, int(given.what))
        else:
            beat(state, given.ai)


if __name__ == "__main__":
    main()
