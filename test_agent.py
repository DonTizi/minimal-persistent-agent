"""python3 test_agent.py: the harness, with an AI that says what it is told."""
import json, os, tempfile, time, unittest
from pathlib import Path

HOME = tempfile.TemporaryDirectory()
os.chdir(HOME.name)
import agent


def block(**fields):
    return "```agent\n" + json.dumps(fields) + "\n```"


CHANGE = dict(kind="change", title="Longer", file="a.toml", old="t = 1", new="t = 9")


class Harness(unittest.TestCase):
    def setUp(self):
        os.chdir(agent.PROJECT)          # another test file may have moved
        agent.STATE.parent.mkdir(exist_ok=True)
        agent.STATE.unlink(missing_ok=True)
        Path("a.toml").write_text("t = 1\n")
        self.state, self.says, self.heard, self.used = agent.load(), [], [], 1
        for name in ("one", "two"):
            agent.AIS[name] = self.ai
        agent.print = lambda *_, **__: None

    def ai(self, prompt, session=None, reads=False):
        self.heard.append((prompt, session, reads))
        says = self.says.pop(0)
        if isinstance(says, Exception):
            raise says
        return says, session or f"s{len(self.heard)}", self.used

    def turn(self, message, *says, ai="one"):
        self.says += says
        agent.turn(self.state, message, ai)

    def last(self):
        return self.state["log"][-1]["text"]

    def test_a_restart_and_another_ai_lose_nothing(self):
        self.turn("The code word is heron.", "Fine.")
        self.state = agent.load()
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
        agent.approve(self.state, 1)
        self.assertEqual(Path("a.toml").read_text(), "t = 9\n")
        for number in (0, 1, 2):
            with self.assertRaises(SystemExit):
                agent.approve(self.state, number)

    def test_a_new_file_is_never_written_over_another(self):
        for name in ("new/b.sql", "a.toml"):
            self.turn("Go", block(**CHANGE | {"file": name, "old": "", "new": "x"}))
        agent.approve(self.state, 1)
        self.assertEqual(Path("new/b.sql").read_text(), "x")
        with self.assertRaises(SystemExit):
            agent.approve(self.state, 2)
        self.assertEqual(Path("a.toml").read_text(), "t = 1\n")

    def test_a_block_is_carried_out_once(self):
        self.turn("Go", block(**CHANGE))
        agent.settle(agent.load(), "one")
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
        agent.beat(self.state, "one")
        self.assertEqual(self.state["goals"][0]["status"], "active")
        self.write("done")
        agent.beat(self.state, "one")
        self.assertEqual(self.state["goals"][0]["status"], "held")
        self.assertEqual(len(self.heard), 1)

    def test_a_missed_goal_wakes_a_thread_that_reads(self):
        self.goal()
        self.write("ERROR")
        self.says = ["The index is gone.\n" + block(**CHANGE)]
        agent.beat(self.state, "one")
        self.assertTrue(self.heard[-1][2])
        self.assertEqual(self.state["cards"][0]["status"], "waiting")

    def test_a_silence_must_be_earned(self):
        for used, words in ((0, "could not check"), (1, "Goal missed")):
            self.goal()
            self.write("ERROR")
            self.used, self.says = used, ["[quiet]"] * 2
            agent.beat(self.state, "one")
            self.assertIn(words, self.last())

    def test_a_report_without_a_read_is_not_passed_on(self):
        self.used = 0
        self.turn("Go", block(kind="thread", title="Look", prompt="x"), "Surely the disk.", "The disk.")
        self.assertIn("without opening a file", self.heard[-1][0])
        self.assertIn("read nothing", self.last())

    def test_a_thread_that_fails_says_so(self):
        self.turn("Go", block(kind="thread", title="Look", prompt="x"), RuntimeError("no network"))
        self.assertIn("no network", self.last())
        self.assertIsNone(agent.load()["open"])

    def test_the_budget_holds(self):
        self.goal()
        self.write("ERROR")
        self.state["runs"] = [time.time()] * agent.RUNS_A_DAY
        agent.beat(self.state, "one")
        self.assertIn("budget", self.last())
        self.assertEqual(len(self.heard), 1)


if __name__ == "__main__":
    unittest.main()
