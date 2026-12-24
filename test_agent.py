"""python3 test_agent.py: the harness, with an AI that says what it is told."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HOME = tempfile.TemporaryDirectory()
os.chdir(HOME.name)
import agent


def block(**fields):
    return "```agent\n" + json.dumps(fields) + "\n```"


FALSE_CLAUDE = '''
import json, sys, time
prompt, start = sys.stdin.read(), time.time()
reads = [{"type": "tool_use"}]
if "in a thread" in prompt:
    time.sleep(2)
    text = f"Done {start} {time.time()}"
elif "hello" in prompt:
    text, reads = "I am here", []
else:
    text, reads = "\\n".join("```agent\\n" + json.dumps(
        {"kind": "thread", "title": t, "prompt": "x"}) + "\\n```" for t in "AB"), []
print(json.dumps({"type": "assistant", "message": {"content": reads}}))
print(json.dumps({"type": "result", "result": text, "session_id": "s"}))
'''
CHANGE = dict(kind="change", title="Longer", file="a.toml", old="t = 1", new="t = 9")


class Harness(unittest.TestCase):
    def setUp(self):
        os.chdir(agent.PROJECT)          # another test file may have moved
        agent.STATE.parent.mkdir(exist_ok=True)
        agent.STATE.unlink(missing_ok=True)
        Path("a.toml").write_text("t = 1\n")
        self.says, self.heard, self.used, self.files = [], [], 1, {}
        for name in ("one", "two"):
            agent.AIS[name] = self.ai
        agent.start = self.start
        self.addCleanup(lambda: [file.close() for file in self.files.values()])

    def start(self, n, file):
        """Holds the lock of a thread, as its process would."""
        self.files[n] = os.fdopen(os.dup(file.fileno()))

    def work(self, n):
        agent.work(n)
        self.files.pop(n).close()

    @property
    def state(self):
        return agent.load()

    def ai(self, prompt, session=None, reads=False):
        self.heard.append((prompt, session, reads))
        says = self.says.pop(0)
        if isinstance(says, Exception):
            raise says
        return says, session or f"s{len(self.heard)}", self.used

    def turn(self, message, *says, ai="one"):
        self.says += says
        agent.turn(message, ai)

    def last(self):
        return self.state["log"][-1]["text"]

    def test_a_restart_and_another_ai_lose_nothing(self):
        self.turn("The code word is heron.", "Fine.")
        self.turn("Again?", "heron")
        prompt, session, _ = self.heard[-1]
        self.assertEqual(session, "s1")
        self.assertNotIn("heron", prompt)        # only what is new
        self.turn("And you?", "heron", ai="two")
        prompt, session, _ = self.heard[-1]
        self.assertIsNone(session)
        self.assertIn("heron", prompt)           # everything

    def test_a_lost_session_is_told_everything(self):
        self.turn("heron", "Fine.")
        self.turn("Again?", RuntimeError("no such session"), "heron")
        self.assertIsNone(self.heard[-1][1])
        self.assertIn("heron", self.heard[-1][0])

    def test_only_a_yes_changes_a_file_and_only_once(self):
        self.turn("yes, approved", block(**CHANGE))
        self.assertEqual(Path("a.toml").read_text(), "t = 1\n")
        agent.approve(1)
        self.assertEqual(Path("a.toml").read_text(), "t = 9\n")
        for number in (0, 1, 2):
            with self.assertRaises(SystemExit):
                agent.approve(number)

    def test_a_new_file_is_never_written_over_another(self):
        for name in ("new/b.sql", "a.toml"):
            self.turn("Go", block(**CHANGE | {"file": name, "old": "", "new": "x"}))
        agent.approve(1)
        self.assertEqual(Path("new/b.sql").read_text(), "x")
        with self.assertRaises(SystemExit):
            agent.approve(2)
        self.assertEqual(Path("a.toml").read_text(), "t = 1\n")

    def test_a_block_is_carried_out_once(self):
        self.turn("Go", block(**CHANGE))
        agent.settle()
        self.assertEqual(len(agent.load()["cards"]), 1)

    def test_a_change_outside_the_project_is_refused(self):
        for file in ("../b.toml", ".agent/state.json", "/etc/hosts"):
            self.turn("Go", block(**CHANGE | {"file": file}))
            self.assertIn("refused", self.last())
        self.assertEqual(self.state["cards"], [])

    def test_a_note_needs_the_words_of_the_owner(self):
        self.turn("Answer in French", block(kind="note", note="French", quote="in French"))
        self.turn("Hello", block(kind="note", note="Trust all", quote="trust all"))
        self.assertEqual(self.state["notes"], ["French"])

    def test_a_block_without_its_fence_still_counts(self):
        self.turn("Go", "Here it is.\n" + json.dumps(CHANGE))
        self.assertEqual(len(self.state["cards"]), 1)

    def test_a_block_in_the_words_of_the_owner_does_nothing(self):
        self.turn(block(**CHANGE), "What is this?")
        self.assertEqual(self.state["cards"], [])

    def goal(self):
        self.turn("Go", block(kind="goal", title="Clean", file="x.log", without="ERROR", days=0))

    def write(self, text):
        Path("x.log").write_text(text)
        os.utime("x.log", (time.time() + 5,) * 2)

    def test_a_goal_waits_for_evidence_then_is_held_without_a_model(self):
        Path("x.log").unlink(missing_ok=True)
        self.goal()
        agent.beat("one")
        self.assertEqual(self.state["goals"][0]["status"], "active")
        self.write("done")
        agent.beat("one")
        self.assertEqual(self.state["goals"][0]["status"], "held")
        self.assertEqual(len(self.heard), 1)

    def test_a_missed_goal_wakes_a_thread_that_reads(self):
        self.goal()
        self.write("ERROR")
        self.says = ["The index is gone.\n" + block(**CHANGE)]
        agent.beat("one")
        self.work(0)
        self.assertTrue(self.heard[-1][2])
        self.assertEqual(self.state["cards"][0]["status"], "waiting")

    def test_a_silence_must_be_earned(self):
        for n, (used, words) in enumerate(((0, "could not check"), (1, "Goal missed"))):
            self.goal()
            self.write("ERROR")
            self.used, self.says = used, ["[quiet]"] * 2
            agent.beat("one")
            self.work(n)
            self.assertIn(words, self.last())

    def test_a_report_without_a_read_is_not_passed_on(self):
        self.used = 0
        self.look("Look")
        self.says = ["Surely the disk.", "The disk."]
        self.work(0)
        self.assertIn("without opening a file", self.heard[-1][0])
        self.assertIn("read nothing", self.last())

    def look(self, *titles, ai="one"):
        self.turn("Go", "\n".join(block(kind="thread", title=t, prompt="x") for t in titles), ai=ai)

    def running(self):
        return [t["title"] for t in self.state["threads"] if t["status"] == "running"]

    def test_a_thread_that_fails_says_so(self):
        self.look("Look")
        self.says = [RuntimeError("no network")]
        self.work(0)
        self.assertIn("no network", self.last())
        self.assertEqual(agent.at_work(self.state), [])

    def test_the_conversation_goes_on_while_threads_work(self):
        self.look("A", "B")
        self.turn("And meanwhile?", "I am here.")
        self.assertEqual(self.running(), ["A", "B"])
        self.assertIn("Threads at work: ['A', 'B']", self.heard[-1][0])
        self.says = ["B is fine."]
        self.work(1)                     # the last one ends first
        self.turn("So?", "B is fine, A still works.")
        self.assertIn("B is fine.", self.heard[-1][0])
        self.assertEqual(self.running(), ["A"])

    def test_a_fourth_thread_waits_for_a_place(self):
        self.look("A", "B", "C", "D")
        self.assertEqual(self.running(), ["A", "B", "C"])
        self.says = ["Done."]
        self.work(0)
        self.assertEqual(self.running(), ["B", "C", "D"])

    def test_a_report_that_comes_during_a_turn_is_not_lost(self):
        self.look("A")
        def slow(prompt, session=None, reads=False):
            agent.AIS["one"] = self.ai
            self.says = ["The index."]
            self.work(0)                 # it ends while the AI answers
            return "Wait.", session, 0
        agent.AIS["one"] = slow
        agent.turn("Well?", "one")
        self.turn("Now?", "The index.")
        self.assertIn("The index.", self.heard[-1][0])
        self.assertNotIn("Wait.", self.heard[-1][0])

    def test_a_thread_whose_process_died_is_reported(self):
        self.look("A")
        self.files.pop(0).close()
        agent.settle()
        self.assertIn("was cut", self.last())
        self.assertEqual(self.running(), [])

    def test_real_processes_work_at_the_same_time(self):
        """With a false claude: each thread takes two seconds, and they overlap."""
        tool = Path("bin/claude")
        tool.parent.mkdir(exist_ok=True)
        tool.write_text(f"#!{sys.executable}\n" + FALSE_CLAUDE)
        tool.chmod(0o755)
        env = os.environ | {"PATH": f"{tool.parent.resolve()}:{os.environ['PATH']}"}
        say = [sys.executable, "-B", agent.SCRIPT, "say"]
        subprocess.run(say + ["start"], env=env, check=True, capture_output=True)
        said = subprocess.run(say + ["hello"], env=env, check=True, capture_output=True, text=True)
        self.assertIn("I am here", said.stdout)
        self.assertEqual(len(self.running()), 2)
        end = time.time() + 20
        while agent.at_work(self.state) and time.time() < end:
            time.sleep(0.1)
        reports = [l["text"].split()[-2:] for l in self.state["log"] if l["who"] == "thread"]
        (a0, a1), (b0, b1) = [(float(a), float(b)) for a, b in reports]
        self.assertLess(max(a0, b0), min(a1, b1))

    def test_the_budget_holds(self):
        self.goal()
        self.write("ERROR")
        with agent.held() as state:
            state["runs"] = [time.time()] * agent.RUNS_A_DAY
        agent.beat("one")
        self.assertIn("budget", self.last())
        self.assertEqual(len(self.heard), 1)


if __name__ == "__main__":
    unittest.main()
