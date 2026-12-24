"""python3 test_phone.py: who may open the page, and what a button does."""
import http.client, os, tempfile, threading, unittest

HOME = tempfile.TemporaryDirectory()
os.chdir(HOME.name)
import phone

ME = {"Tailscale-User-Login": "me@example.com"}
HERE = ME | {"Sec-Fetch-Site": "same-origin"}


class Page(unittest.TestCase):
    def setUp(self):
        phone.OWNER, self.started = "me@example.com", []
        phone.start = lambda *order: self.started.append(order)
        phone.Phone.log_message = lambda *_: None
        self.server = phone.ThreadingHTTPServer(("127.0.0.1", 0), phone.Phone)
        threading.Thread(target=self.server.serve_forever).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, headers, body=None):
        line = http.client.HTTPConnection(*self.server.server_address)
        line.request(method, path, body, headers)
        answer = line.getresponse()
        text = answer.read().decode()
        line.close()
        return answer.status, text

    def test_only_the_owner_reads(self):
        self.assertEqual(self.ask("GET", "/", {})[0], 403)
        other = {"Tailscale-User-Login": "you@example.com"}
        self.assertEqual(self.ask("GET", "/", other)[0], 403)
        self.assertEqual(self.ask("GET", "/", ME)[0], 200)

    def test_another_site_presses_nothing(self):
        away = ME | {"Sec-Fetch-Site": "cross-site"}
        for headers in ({}, ME, away):
            self.assertEqual(self.ask("POST", "/approve", headers, "what=1")[0], 403)
        self.assertEqual(self.ask("POST", "/beat", HERE, "what=1")[0], 403)
        self.assertEqual(self.started, [])

    def test_the_owner_writes_and_approves(self):
        self.assertEqual(self.ask("POST", "/say", HERE, "what=Why+now%3F")[0], 303)
        self.ask("POST", "/approve", HERE, "what=1")
        self.assertEqual(self.started, [("say", "Why now?"), ("approve", "1")])

    def test_only_what_waits_has_a_button_and_a_text_stays_a_text(self):
        card = {"title": "<b>", "status": "waiting"}
        page = phone.page({"log": [{"who": "claude", "text": "<script>"}],
                           "cards": [card | {"status": "applied"}, card],
                           "threads": [{"title": "Look", "status": "running"}]})
        self.assertIn("At work: Look", page)
        self.assertNotIn("<script>", page)
        self.assertNotIn("Approve 1", page)
        self.assertIn("Approve 2: &lt;b&gt;", page)


if __name__ == "__main__":
    unittest.main()
