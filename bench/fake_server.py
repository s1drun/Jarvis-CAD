"""A fake llama-server for testing the bench without a GPU model.

It answers /health, /v1/models and /v1/chat/completions. Which reply it gives is found from the request text
(matched against requests.json) and the round (how many assistant turns the conversation already has).

  python bench/fake_server.py --port 8093                       every request gets its reference answer
  python bench/fake_server.py --port 8093 --scenario s.json     scripted replies per request and round
  python bench/fake_server.py --requests bench/requests-hard100.json --reference bench/reference-hard100
                                                                another request set and its reference answers

A scenario file: {"S01": ["@broken", "@ref"], "S02": ["@wrong_size", "@wrong_size", ...], ...}
  @ref          the reference script (reference/ID.py) or reference refusal (reference/ID.txt)
  @broken       a script with an error  @wrong_size  a script that runs but makes a 10 mm cube
  @two_solids   two cubes apart         @no_code     prose without code   @cannot  a CANNOT: line
  anything else is sent as the reply text itself. Past the end of a list, the last entry repeats.
Requests not in the scenario get @ref.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORBIDDEN_PORTS = {9931, 8765, 8799}  # in use by other programs on this PC

CANNED = {
    "@broken": "```python\nimport cadquery as cq\nresult = cq.Workplane('XY').box(10, 10).extrude(5)\n```",
    "@wrong_size": "```python\nimport cadquery as cq\nresult = cq.Workplane('XY').box(10, 10, 10)\n```",
    "@two_solids": ("```python\nimport cadquery as cq\na = cq.Workplane('XY').box(10, 10, 10)\n"
                    "b = cq.Workplane('XY').box(10, 10, 10).translate((30, 0, 0))\nresult = a.union(b)\n```"),
    "@no_code": "I would make a nice part for you with a box and some holes.",
    "@cannot": "CANNOT: this needs moving parts; I can make a single bracket instead.",
}


def reference_reply(rid: str, refdir: Path = HERE / "reference") -> str:
    py, txt = refdir / f"{rid}.py", refdir / f"{rid}.txt"
    if py.exists():
        return "Here is the script.\n\n```python\n" + py.read_text(encoding="utf-8").strip() + "\n```\n"
    if txt.exists():
        return txt.read_text(encoding="utf-8").strip()
    return CANNED["@no_code"]


class Responder:
    def __init__(self, scenario: dict[str, list[str]] | None = None, requests_path: Path = HERE / "requests.json",
                 refdir: Path = HERE / "reference"):
        self.refdir = Path(refdir)
        reqs = json.loads(requests_path.read_text(encoding="utf-8"))["requests"]
        self.by_text = {r["text"].strip(): r["id"] for r in reqs}
        self.scenario = scenario or {}
        self.log: list[dict] = []  # what was asked, for tests
        self.lock = threading.Lock()

    def reply(self, messages: list[dict]) -> str:
        users = [m for m in messages if m.get("role") == "user"]
        rid = self.by_text.get(users[0]["content"].strip(), "?") if users else "?"
        rnd = sum(1 for m in messages if m.get("role") == "assistant")
        plan = self.scenario.get(rid, ["@ref"])
        entry = plan[min(rnd, len(plan) - 1)]
        text = reference_reply(rid, self.refdir) if entry == "@ref" else CANNED.get(entry, entry)
        with self.lock:
            self.log.append({"id": rid, "round": rnd, "entry": entry, "last_user": users[-1]["content"] if users else ""})
        return text


def make_handler(responder: Responder):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, obj: dict) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self._send(200, {"status": "ok"})
            elif self.path == "/v1/models":
                self._send(200, {"data": [{"id": "fake"}]})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                self._send(404, {"error": "not found"})
                return
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            text = responder.reply(body.get("messages", []))
            self._send(200, {"choices": [{"index": 0, "finish_reason": "stop",
                                          "message": {"role": "assistant", "content": text}}],
                             "usage": {"prompt_tokens": 100, "completion_tokens": max(1, len(text) // 4)}})

    return Handler


def serve(port: int, responder: Responder) -> ThreadingHTTPServer:
    """Start on 127.0.0.1 in a background thread; port 0 picks a free one (never one of FORBIDDEN_PORTS)."""
    while True:
        server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(responder))
        if server.server_address[1] not in FORBIDDEN_PORTS:
            break
        server.server_close()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8093)
    ap.add_argument("--scenario")
    ap.add_argument("--requests", default=str(HERE / "requests.json"), help="request set the texts come from")
    ap.add_argument("--reference", default=str(HERE / "reference"), help="folder of reference answers")
    args = ap.parse_args(argv)
    if args.port in FORBIDDEN_PORTS:
        ap.error(f"port {args.port} is used by another program")
    scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8")) if args.scenario else None
    server = serve(args.port, Responder(scenario, Path(args.requests), Path(args.reference)))
    print(f"fake llama-server on http://127.0.0.1:{server.server_address[1]} (Ctrl+C to stop)", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
