"""A minimal persistent agent: one conversation, two AI tools, and
threads that work beside it.

  python3 agent.py say "Why did the export fail?" [--ai codex]
  python3 agent.py read
  python3 agent.py approve 1
  python3 agent.py beat

Run it from the folder of a project, with Claude Code or Codex installed
and signed in. Tested on macOS with Python 3.14. The state is in
.agent/state.json.
"""
import argparse, fcntl, json, os, re, subprocess, sys, time
from contextlib import contextmanager
from pathlib import Path

SCRIPT = Path(__file__).resolve()
HERE = SCRIPT.parent
PROJECT = Path.cwd().resolve()
STATE = PROJECT / ".agent/state.json"
SYSTEM = (HERE / "system.md").read_text()
METHOD = (HERE / "investigate.md").read_text()
DAY = 86400
RUNS_A_DAY = 4
AT_ONCE = 3


# ---- The state: one file, written whole, by one process at a time ----

def lock(name, wait=True):
    """A lock lasts as long as its file is open, also in another process."""
    file = open(STATE.parent / f"{name}.lock", "w")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except BlockingIOError:
        file.close()
        raise
    return file


@contextmanager
def held():
    """The state, read fresh and held. No AI is ever called inside."""
    with lock("state"):
        state = load()
        yield state
        save(state)


def load():
    state = {"log": [], "sessions": {}, "ledger": [], "notes": [],
             "cards": [], "goals": [], "runs": [], "threads": [], "shown": 0}
    return state | (json.loads(STATE.read_text()) if STATE.exists() else {})


def save(state):
    draft = STATE.with_suffix(".new")
    draft.write_text(json.dumps(state, indent=1, ensure_ascii=False))
    os.replace(draft, STATE)         # never a half-written file


def add(state, who, text):
    state["log"].append({"who": who, "text": text})
    save(state)


def read():
    """Shows what is new to the owner, and what is at work."""
    with held() as state:
        for line in state["log"][state["shown"]:]:
            if line["who"] != "owner":
                print(f"[{line['who']}] {line['text']}\n", flush=True)
        state["shown"] = len(state["log"])
        for title in at_work(state):
            print(f"[at work] {title}", flush=True)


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


# ---- A turn: one at a time, while the threads go on ----

def turn(message, ai):
    with lock("turn"):
        with held() as state:
            add(state, "owner", message)
            session = state["sessions"].get(ai)
            seen = len(state["log"])
            prompt = news(state, ai, session)
            whole = news(state, ai, None)
        try:
            text, session, _ = AIS[ai](prompt, session and session["id"])
        except RuntimeError:
            if not session:
                raise
            text, session, _ = AIS[ai](whole)   # it is lost: a new one
        with held() as state:
            add(state, ai, text)
            # A report may have come meanwhile: it is still news to this AI.
            state["sessions"][ai] = {"id": session, "seen": seen}
    settle()


def news(state, ai, session):
    """How things are now, and what this session has not read or said."""
    log = state["log"]
    if session:
        log = [line for line in log[session["seen"]:] if line["who"] != ai]
    said = "\n\n".join(f"[{line['who']}] {line['text']}" for line in log)
    return (f"{standing(state)}\n\n# What was said\n\n{said}\n\n"
            "# Before you answer\n\nNothing starts and nothing is kept "
            "without its block. Did I ask for work, or say how you must act "
            "from now on? Then end with the thread or the note block.")


def standing(state):
    waiting = [card["title"] for card in state["cards"]
               if card["status"] == "waiting"]
    goals = [f"{goal['title']}: {goal['status']}" for goal in state["goals"]]
    return ("# Now\n\nYou are in the conversation.\n"
            f"Time: {time.strftime('%A %Y-%m-%d %H:%M')}\n"
            f"Notes: {json.dumps(state['notes'], ensure_ascii=False)}\n"
            f"Threads at work: {at_work(state)}\n"
            f"Changes that wait for a yes: {waiting}\nGoals: {goals}")


# ---- The blocks: what a reply asks for ----

BLOCK = re.compile(r"^```agent\n(.*?)\n```", re.S | re.M)
BARE = re.compile(r'^\{"kind".*\}$', re.M)   # an AI may forget the fence


def settle():
    """Carries out each block of the log once, also after a crash."""
    with held() as state:
        for i, line in enumerate(state["log"]):
            if line["who"] in ("owner", "harness"):
                continue
            text = line["text"]
            blocks = BLOCK.findall(text) or BARE.findall(text)
            for n, found in enumerate(blocks):
                key = f"{i}.{n}"
                if key in state["ledger"]:
                    continue
                state["ledger"].append(key)
                save(state)          # before the action, not after
                try:
                    act(state, json.loads(found), line["who"])
                except (KeyError, TypeError, ValueError) as error:
                    add(state, "harness", f"A block was refused: {error!r}")
    launch()


def act(state, block, who):
    kind = block["kind"]
    if kind == "thread" and who != "thread":
        queue(state, block["title"], block["prompt"], who)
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


# ---- The threads: a process and a session each, which only read ----

def queue(state, title, matter, ai, alone=False):
    state["threads"].append({"title": str(title), "matter": str(matter),
                             "ai": ai, "alone": alone, "status": "waiting"})


def at_work(state):
    return [thread["title"] for thread in state["threads"]
            if thread["status"] in ("waiting", "running")]


def launch():
    """Starts what waits, three at once, and reports what was cut."""
    with held() as state:
        running = 0
        for n, thread in enumerate(state["threads"]):
            if thread["status"] == "running":
                try:
                    lock(f"thread-{n}", wait=False).close()
                except BlockingIOError:
                    running += 1     # its process still holds the lock
                else:
                    thread["status"] = "cut"
                    add(state, "harness",
                        f"“{thread['title']}” was cut. Ask again.")
        for n, thread in enumerate(state["threads"]):
            if thread["status"] == "waiting" and running < AT_ONCE:
                running += 1
                thread["status"] = "running"
                with lock(f"thread-{n}") as file:
                    start(n, file)


def start(n, file):
    """The process receives the lock, and frees it when it ends."""
    subprocess.Popen([sys.executable, SCRIPT, "work", str(n)], cwd=PROJECT,
                     pass_fds=[file.fileno()], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def work(n):
    """What the process of a thread does. The state is not held meanwhile."""
    with held() as state:            # after launch() has saved
        thread, notes = state["threads"][n], state["notes"]
    text = investigate(thread, notes)
    with held() as state:
        state["threads"][n]["status"] = "done"
        if text.strip() != "[quiet]":
            add(state, "thread", f"{thread['title']}\n\n{text}")
    settle()


def investigate(thread, notes):
    prompt = f"You are in a thread.\n\n{METHOD}\n\n"
    prompt += f"# The matter\n\n{thread['title']}\n{thread['matter']}\n\n"
    prompt += f"Notes: {json.dumps(notes, ensure_ascii=False)}"
    prompt += ("\n\nOpen the files here yourself, now. If a file can carry "
               "the repair, end with its change block: without it I "
               "cannot say yes.")
    if thread["alone"]:
        prompt += ("\n\nNobody asked for this right now. If there is "
                   "nothing new to say, answer only [quiet].")
    ai = AIS[thread["ai"]]
    try:
        text, _, used = ai(prompt, reads=True)
        if not used:                 # an answer must be earned
            prompt += "\n\nYou answered without opening a file. Read first."
            text, _, used = ai(prompt, reads=True)
    except RuntimeError as error:
        return f"I stopped before the end: {error}"
    return text if used else "I could not check this: the AI read nothing."


# ---- The owner's yes ----

def approve(number):
    with held() as state:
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

def beat(ai):
    now = time.time()
    with held() as state:
        for goal in state["goals"]:
            path = inside(goal["file"])
            if goal["status"] != "active" or not path.exists():
                continue
            if path.stat().st_mtime <= goal["checked"]:
                continue             # no new evidence: the goal waits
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
    settle()


def wake(state, goal, ai, now):
    state["runs"] = [at for at in state["runs"] if now - at < DAY]
    if len(state["runs"]) >= RUNS_A_DAY:
        return add(state, "harness", "The budget of the day is spent.")
    state["runs"].append(now)
    queue(state, goal["title"], f"“{goal['without']}” is in "
          f"{goal['file']}. Find out why.", ai, alone=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("do", choices=["say", "read", "approve", "beat",
                                       "work"])
    parser.add_argument("what", nargs="?", default="")
    parser.add_argument("--ai", choices=AIS, default="claude")
    given = parser.parse_args()
    STATE.parent.mkdir(exist_ok=True)
    if given.do == "work":                   # only launch() asks for this
        return work(int(given.what))
    settle()                                 # what a crash left undone
    if given.do == "say":
        turn(given.what, given.ai)
    elif given.do == "approve":
        approve(int(given.what))
    elif given.do == "beat":
        beat(given.ai)
    read()


if __name__ == "__main__":
    main()
