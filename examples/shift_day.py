"""Run the frozen race services or hold a selected loopback HTTP reply."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from examples.http_day import running_server
from race.clock.source import RaceClock
from race.referee_http import make_referee_handler
from race.timing_http import make_timing_handler

HOST = "127.0.0.1"


def send(base, method, path, data, *, status=200):
    if method == "GET":
        wire = Request(base + path + "?" + urlencode(data))
    else:
        wire = Request(base + path, json.dumps(data).encode(),
                       {"Content-Type": "application/json"}, method=method)
    with exchange(wire) as response:
        body = json.load(response)
        if response.status != status:
            raise AssertionError(f"{method} {path}: expected {status}, got {response.status}: {body!r}")
        return body


def exchange(request):
    opener = build_opener(ProxyHandler({}))
    try:
        return opener.open(request, timeout=12)
    except HTTPError as error:
        return error


@dataclass
class HeldReply:
    method: str | None
    path: str | None
    drop: bool
    arrived: Event = field(default_factory=Event)
    release: Event = field(default_factory=Event)


@contextmanager
def relay(target):
    lock = Lock()
    armed = None

    @contextmanager
    def hold_next(method=None, path=None, *, drop=False):
        nonlocal armed
        rule = HeldReply(method, path, drop)
        with lock:
            if armed is not None:
                raise RuntimeError("a reply gate is already armed")
            armed = rule
        try:
            yield rule
        finally:
            with lock:
                if armed is rule:
                    armed = None
            rule.release.set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def forward(self):
            nonlocal armed
            with lock:
                rule = armed
                if rule is not None and (rule.method is None or rule.method == self.command) and (
                    rule.path is None or rule.path == urlsplit(self.path).path
                ):
                    armed = None
                else:
                    rule = None
            size = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(size) if size or self.command == "POST" else None
            headers = {key: value for key, value in self.headers.items()
                       if key.lower() not in {"host", "connection"}}
            try:
                with exchange(Request(target + self.path, body, headers, method=self.command)) as response:
                    status, data = response.status, response.read()
                    response_headers = list(response.headers.items())
            except (OSError, URLError):
                self.send_error(502)
                return
            if rule is not None:
                rule.arrived.set()
                if not rule.release.wait(10):
                    self.send_error(504)
                    return
                if rule.drop:
                    self.close_connection = True
                    return
            try:
                self.send_response_only(status)
                for key, value in response_headers:
                    if key.lower() not in {"connection", "transfer-encoding", "content-length"}:
                        self.send_header(key, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        do_GET = do_POST = forward

    with running_server(Handler) as url:
        yield url, hold_next


def serve_role(role, db, port, tick_file=None):
    clock = RaceClock(lambda: int(tick_file.read_text(encoding="utf-8"))) if tick_file else RaceClock()
    factory = make_referee_handler if role == "referee" else make_timing_handler
    base = factory(db, clock)

    class Handler(base):
        def do_GET(self):
            if self.path == "/ready":
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            super().do_GET()

    with ThreadingHTTPServer((HOST, port), Handler) as server:
        print(f"http://{HOST}:{server.server_port}", flush=True)
        server.serve_forever()


@contextmanager
def service(role, db, *, tick_file=None, referee_url=None):
    command = [sys.executable, "-B", "-m", "examples.shift_day", "worker", role, str(db)]
    if tick_file is not None:
        command.extend(("--tick-file", str(tick_file)))
    env = dict(os.environ)
    if referee_url is not None:
        env["POINTWISE_REFEREE_URL"] = referee_url
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True, env=env) as proc:
        try:
            if not select.select([proc.stdout], [], [], 8)[0]:
                raise RuntimeError(f"{role} did not start")
            url = proc.stdout.readline().strip()
            if not url.startswith(f"http://{HOST}:"):
                raise RuntimeError(f"{role} failed to start: {url!r}")
            yield url
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def set_tick(path, tick):
    temporary = path.with_suffix(".next")
    temporary.write_text(str(tick), encoding="utf-8")
    temporary.replace(path)


def probe():
    with TemporaryDirectory(prefix="race-shift-") as directory:
        root = Path(directory)
        tick = root / "tick"
        set_tick(tick, 1000)
        with service("referee", root / "referee.sqlite", tick_file=tick) as referee, relay(referee) as peer:
            proxy, hold_next = peer
            with service("timing", root / "timing.sqlite", tick_file=tick, referee_url=proxy) as timing:
                meeting = {"meeting_id": "handoff"}
                send(timing, "POST", "/courses", {"course_id": "short", "gates": ["Z", "A"]})
                opened = send(timing, "POST", "/meetings", {**meeting, "course_id": "short"})
                send(referee, "POST", "/clock/meetings", {**meeting, "opening_tick": opened["opening_tick"]})
                entry = send(timing, "POST", "/entries", {**meeting, "runner_id": "lin"})
                set_tick(tick, 1012)
                for number, kind in ((1, "stop"), (2, "resume")):
                    send(referee, "POST", "/clock/actions", {**meeting, "request_id": str(number), "kind": kind})
                with ThreadPoolExecutor(max_workers=1) as pool:
                    with hold_next("GET", "/clock/notices") as gate:
                        old = pool.submit(send, proxy, "GET", "/clock/notices", meeting)
                        if not gate.arrived.wait(5):
                            raise AssertionError("the referee reply did not reach the relay")
                        third = send(referee, "POST", "/clock/actions", {**meeting, "request_id": "3", "kind": "stop"})
                        current = send(referee, "GET", "/clock/notices", meeting)
                        accepted = send(timing, "POST", "/clock/notices", current[0])
                        crossing = send(timing, "POST", "/crossings", {**meeting, "entry_id": entry["entry_id"],
                                                                    "request_id": "start", "gate_id": "Z"})
                        set_tick(tick, 1015)
                        wide = send(referee, "POST", "/clock/coverage", {**meeting, "through": 15})
                        narrow = send(referee, "POST", "/clock/coverage", {**meeting, "through": 12})
                        assert send(timing, "POST", "/clock/coverage", wide) == wide
                    earlier = old.result()
                assert [item["action_id"] for item in earlier] == [1, 2]
                assert [item["action_id"] for item in current] == [1, 2, 3]
                assert accepted == earlier[0] and third["second"] == crossing["second"] == 12
                assert (narrow["through"], narrow["prefix_count"], wide["through"], wide["prefix_count"]) == (12, 0, 15, 3)
                print(json.dumps({"earlier_notices": earlier, "later_notices": current, "accepted_notice": accepted,
                                  "crossing": crossing, "narrow_coverage": narrow, "accepted_coverage": wide}))


def record():
    with TemporaryDirectory(prefix="race-shift-") as directory:
        root = Path(directory)
        tick = root / "tick"
        set_tick(tick, 1000)
        with service("referee", root / "referee.sqlite", tick_file=tick) as referee, \
                service("timing", root / "timing.sqlite", tick_file=tick, referee_url=referee) as timing:
            meeting = {"meeting_id": "handoff"}
            send(timing, "POST", "/courses", {"course_id": "short", "gates": ["Z", "A"]})
            opened = send(timing, "POST", "/meetings", {**meeting, "course_id": "short"})
            registration = {**meeting, "opening_tick": opened["opening_tick"], "shift_records": True}
            answer = send(referee, "POST", "/clock/meetings", registration)
            assert answer == registration
            send(timing, "POST", "/entries", {**meeting, "runner_id": "lin"})
            set_tick(tick, 1012)
            send(referee, "POST", "/clock/actions", {**meeting, "request_id": "1", "kind": "stop"})
            send(referee, "POST", "/clock/actions", {**meeting, "request_id": "2", "kind": "resume"})
            first, second = send(referee, "GET", "/clock/notices", meeting)
            # The timing desk has only received action 1 when the shift begins.
            send(timing, "POST", "/clock/notices", first)
            set_tick(tick, 1015)
            wide = send(referee, "POST", "/clock/coverage", {**meeting, "through": 15})
            narrow = send(referee, "POST", "/clock/coverage", {**meeting, "through": 12})
            send(timing, "POST", "/clock/coverage", wide)
            # The referee signs another action during the handover window.
            send(referee, "POST", "/clock/actions", {**meeting, "request_id": "3", "kind": "stop"})
            first_record = send(timing, "POST", "/shift-records", {**meeting, "request_id": "shift-1"})
            assert [item["action_id"] for item in first_record["issued"]["notices"]] == [1, 2, 3]
            assert [item["action_id"] for item in first_record["received"]["notices"]] == [1]
            assert [item["action_id"] for item in first_record["owed"]["notices"]] == [2, 3]
            assert [item["through"] for item in first_record["issued"]["coverages"]] == [12, 15]
            assert [item["through"] for item in first_record["owed"]["coverages"]] == [12]
            # The owed originals are re-posted through the original timing entries.
            for notice in first_record["owed"]["notices"]:
                send(timing, "POST", "/clock/notices", notice)
            send(timing, "POST", "/clock/coverage", narrow)
            second_record = send(timing, "POST", "/shift-records", {**meeting, "request_id": "shift-2"})
            assert not second_record["owed"]["notices"] and not second_record["owed"]["coverages"]
            # Same parameters replay the fixed copy; the old record stays unchanged.
            assert send(timing, "POST", "/shift-records", {**meeting, "request_id": "shift-1"}) == first_record
            assert send(timing, "GET", "/shift-records", {**meeting, "request_id": "shift-1"}) == first_record
        # Reopen both services with the original databases: signed copies are still queryable.
        with service("referee", root / "referee.sqlite", tick_file=tick) as referee, \
                service("timing", root / "timing.sqlite", tick_file=tick, referee_url=referee) as timing:
            stored = send(timing, "GET", "/shift-records", {**meeting, "request_id": "shift-1"})
            assert stored == first_record
            assert send(timing, "POST", "/shift-records", {**meeting, "request_id": "shift-1"}) == first_record
            print(json.dumps({"opening": answer, "first_record": first_record,
                              "settled_record": second_record, "reopened_record": stored}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    start = modes.add_parser("start")
    start.add_argument("--host", choices=[HOST], default=HOST)
    start.add_argument("--port", type=int, default=8765)
    start.add_argument("--db-dir", type=Path, default=Path.cwd())
    modes.add_parser("probe")
    modes.add_parser("record")
    worker = modes.add_parser("worker")
    worker.add_argument("role", choices=["referee", "timing"])
    worker.add_argument("db", type=Path)
    worker.add_argument("--tick-file", type=Path)
    args = parser.parse_args()
    if args.mode == "start":
        args.db_dir.mkdir(parents=True, exist_ok=True)
        with service("referee", args.db_dir / "referee.sqlite") as url:
            os.environ["POINTWISE_REFEREE_URL"] = url
            print(f"Referee: {url}", flush=True)
            serve_role("timing", args.db_dir / "timing.sqlite", args.port)
    elif args.mode == "worker":
        serve_role(args.role, args.db, 0, args.tick_file)
    elif args.mode == "record":
        record()
    else:
        probe()


if __name__ == "__main__":
    main()
