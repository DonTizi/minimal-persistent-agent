"""The same conversation on your phone, through your own private network.

  OWNER=you@example.com python3 /path/to/phone.py     # from the project
  tailscale serve --bg 8765                           # once

It listens on this computer only. Tailscale brings the phone to it, and says
who is there: anyone but the owner is refused.
"""
import os, subprocess, sys
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import agent

OWNER = os.environ.get("OWNER", "")
PORT = 8765
PAGE = """<!doctype html><meta name=viewport content="width=device-width">
<title>My agent</title><style>
body{font:17px/1.45 system-ui;max-width:640px;margin:auto;padding:16px}
p{white-space:pre-wrap;overflow-wrap:anywhere;background:#eceae4;
padding:10px 14px;border-radius:18px}.owner{background:#ffceb1}
input,button{font:inherit;padding:10px 14px;border-radius:20px}
</style>%s<form method=post action=/say><input name=what required
placeholder=Message> <button>Send</button></form>
<a href=/>Refresh</a>"""


def page(state):
    said = "".join(f'<p class="{line["who"]}">{escape(line["text"])}</p>'
                   for line in state["log"])
    asks = "".join(
        f'<form method=post action=/approve><button name=what value={n}>'
        f'Approve {n}: {escape(card["title"])}</button></form>'
        for n, card in enumerate(state["cards"], start=1)
        if card["status"] == "waiting")
    work = "".join(f"<p>At work: {escape(title)}</p>"
                   for title in agent.at_work(state))
    return PAGE % (said + work + asks)


def start(do, what):
    """A turn can take minutes: it runs apart, and the page does not wait."""
    subprocess.Popen([sys.executable, agent.__file__, do, "--", what],
                     cwd=agent.PROJECT, start_new_session=True)


class Phone(BaseHTTPRequestHandler):
    def allowed(self):
        # Tailscale writes this header itself and removes a forged one.
        return OWNER and self.headers["Tailscale-User-Login"] == OWNER

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        body = page(agent.load()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # Another site open on the phone must not press the button.
        mine = self.headers["Sec-Fetch-Site"] == "same-origin"
        do = self.path.strip("/")
        if not (self.allowed() and mine and do in ("say", "approve")):
            return self.send_error(403)
        size = min(int(self.headers["Content-Length"] or 0), 100_000)
        form = parse_qs(self.rfile.read(size).decode())
        if what := form.get("what", [""])[0].strip():
            start(do, what)
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()


if __name__ == "__main__":
    if not OWNER:
        raise SystemExit("Set OWNER to your Tailscale login first.")
    ThreadingHTTPServer(("127.0.0.1", PORT), Phone).serve_forever()
