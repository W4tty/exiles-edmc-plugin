"""Following a neutron trip (0.10.0, 2026-12-07): the list of stops on the ops site follows the pilot by itself, and
the next stop is copied on arrival, so there is no window to switch to in flight.

A pilot plots a trip on the ops site (Routes, Neutron) while signed in, and the site keeps its stops. After every
arrival (a jump, a carrier jump, a login) the plugin tells the site the system it is in. When that system is a stop of
one of the pilot's trips, the site answers with the name of the next stop: it goes on the clipboard, ready to paste
into the galaxy map, and the page on the site ticks the stop by itself. In a system that is no stop the site says so
and nothing happens: the clipboard is the pilot's own everywhere else.

The journal hook only notes the arrival. The ask is made on this module's own thread, one at a time, and a short
queue holds the few that could wait (the newest wins: where the pilot is now is what counts). An arrival older than
OLD_AFTER seconds is not asked about: a line read after the fact, by then the pilot is somewhere else. Nothing here
touches the clipboard; the answer goes to the interface through notify("route", ...), and the interface, on EDMC's own
thread, copies the name and says so on the strip."""
from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any, Callable, Optional

from .journal import epoch

ARRIVALS = frozenset({"FSDJump", "CarrierJump", "Location"})
OLD_AFTER = 300.0        # seconds: an arrival written longer ago than this is history, not where the pilot is
SHOWN_FOR = 5400.0       # seconds the strip keeps naming the next stop after the last arrival on a trip
WAITING_MOST = 3         # arrivals that wait for the worker; one more pushes the oldest out
NAME_MOST = 80           # no system's name is longer


class RouteFollower:
    def __init__(self, ask: Callable[[str], tuple], log: logging.Logger, notify: Callable[[str, Any], None],
                 on: Callable[[], bool] = lambda: True, clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time):
        """ask(system) -> (status_code, parsed_json_or_None): the site told where the pilot arrived.
        on() -> whether to ask at all (the plugin is paired)."""
        self._ask = ask
        self._log = log
        self._notify = notify
        self._on = on
        self._clock = clock
        self._wall = wall
        self._waiting: "queue.Queue[str]" = queue.Queue()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._seen: Optional[tuple] = None        # (time, system) of the arrival noted last: a line met twice asks once
        self.route: Optional[dict] = None         # the site's last word of a trip: to, at, of, here, next, done
        self.route_at: Optional[float] = None     # the clock then
        self.copied: Optional[bool] = None        # the next stop is on the clipboard (True), could not be put there (False)
        self.asked = 0                            # how many times the site was asked, answered or not
        self.error: Optional[str] = None          # why the last ask failed, in words; None once one went through

    # ----- lifecycle ------------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="EDMC_Exiles route", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._waiting.put("")       # wakes the worker

    # ----- from the journal hooks -----------------------------------------------------------------------------------
    def arrived(self, entry: dict) -> bool:
        """A journal entry. When it says the pilot has just arrived in a system, that system waits to be asked about.
        True when it was taken."""
        if not isinstance(entry, dict) or entry.get("event") not in ARRIVALS or not self._on():
            return False
        system = entry.get("StarSystem")
        if not isinstance(system, str) or not system.strip() or len(system) > NAME_MOST:
            return False
        stamp = entry.get("timestamp")
        when = epoch(stamp)
        if when is not None and self._wall() - when > OLD_AFTER:
            return False
        if self._seen == (stamp, system):
            return False
        self._seen = (stamp, system)
        while self._waiting.qsize() >= WAITING_MOST:
            try:
                self._waiting.get_nowait()
            except queue.Empty:
                break
        self._waiting.put(system.strip())
        return True

    # ----- the worker -------------------------------------------------------------------------------------------------
    def _run(self) -> None:
        while not self._stop.is_set():
            system = self._waiting.get()
            if self._stop.is_set():
                return
            if system:
                self.ask_now(system)

    def work_waiting(self) -> int:
        """Ask about everything that waits, on the caller's thread: for the tests and the replay tool, which run no
        worker. Returns how many were asked."""
        done = 0
        while True:
            try:
                system = self._waiting.get_nowait()
            except queue.Empty:
                return done
            if system:
                self.ask_now(system)
                done += 1

    def ask_now(self, system: str) -> Optional[dict]:
        """Tell the site the pilot arrived in this system. The trip's place and next stop when the system is a stop
        of one of the pilot's trips, else None. A failed ask is only noted: the next arrival asks again."""
        self.asked += 1
        try:
            status, answer = self._ask(system)
        except Exception as e:
            self.error = f"the site did not answer ({e.__class__.__name__})"
            return None
        if status != 200 or not isinstance(answer, dict):
            self.error = f"the site answered HTTP {status}"
            return None
        self.error = None
        got = answer.get("route")
        if not isinstance(got, dict) or not isinstance(got.get("to"), str):
            return None                 # no stop of a trip: the line the strip shows, if any, stays as it is
        nxt = got.get("next")
        route = {"to": got["to"], "here": got.get("here") if isinstance(got.get("here"), str) else system,
                 "at": _whole(got.get("at")), "of": _whole(got.get("of")),
                 "next": nxt.strip() if isinstance(nxt, str) and nxt.strip() and len(nxt) <= NAME_MOST else None,
                 "done": bool(got.get("done"))}
        self.route, self.route_at, self.copied = route, self._clock(), None
        self._notify("route", dict(route))
        return route

    # ----- for the interface ------------------------------------------------------------------------------------------
    def shown(self) -> Optional[dict]:
        """The trip's last word while it is fresh enough for the strip to name the next stop."""
        if self.route is None or self.route_at is None or self._clock() - self.route_at > SHOWN_FOR or not self._on():
            return None
        return self.route


def _whole(v: Any) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0
