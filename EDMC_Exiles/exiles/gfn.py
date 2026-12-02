"""GeForce Now (0.8.0, 2026-12-02): for pilots who play Elite on GeForce Now, the journal comes from Frontier through
the ops site and is written where EDMC reads it.

On GeForce Now the game runs on NVIDIA's machine and writes its journal there, so nothing writes one where EDMC runs.
Frontier keeps a copy of every pilot's journal, and the ops site reads it with the pilot's own Frontier link
(GET /api/plugin/journal, by this plugin's site token; the site asks Frontier at most once in 45 seconds a pilot). With
the switch on, this asks the site about once a minute and writes the lines into a folder of its own the way the game
would: Journal.<time>.01.log, a new file at each Fileheader. EDMC, pointed at that folder, hands the lines to BGS Tally
and to this plugin as for anyone else, a minute or two after the game wrote them.

Frontier keeps the journal alone: no Status, Cargo, Market or NavRoute file comes this way.

The site's day is the day (the PC's clock may be off). A day that has turned at the site is read to its end first, and a
session that runs past midnight carries on in the same file. Each ask goes back OVERLAP lines before the place reached
and skips every line already written (by its digest), so a chunk Frontier holds twice, or drops later, never costs a line
and never writes one twice; two lines the same to the letter are one line here. Nothing in the folder is ever deleted:
the game keeps its own journals for good too."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

EVERY = 60.0              # a round a minute while the switch is on
SOON = 2.0                # the next page at once when the site says there is more
QUIET = 300.0             # after a refusal, trouble, or Frontier asking us to slow down: five minutes
BUSY_WAIT = 15.0          # the site is reading Frontier for this pilot already: its own word on when, else this
OVERLAP = 25              # lines asked again before the place reached
TURN_WAIT = 1800.0        # after the site's day has turned, how long the old day's end is waited for
RECENT = 2 * 86400.0      # files touched this recently are read for the digests of what was written
FRESH = 1200.0            # a newest line this recent, with a session on, is a pilot in the game (the core's in_game)
STATE = "gfn.at"
FILE_NAME = "Journal.{stamp}.01.log"
LINE_END = "\r\n"         # as the game writes them


def default_folder() -> Path:
    """Where the journal is written: beside the game's own Saved Games folder when the PC has one."""
    home = Path.home()
    saved = home / "Saved Games"
    return (saved if saved.is_dir() else home) / "Exiles GeForce Now"


def digest(line: str) -> str:
    return hashlib.blake2b(line.encode("utf-8"), digest_size=8).hexdigest()


def file_stamp(stamp: Any) -> Optional[str]:
    """A journal time as the game names its files: 2026-12-02T19:05:12Z becomes 2026-12-02T190512."""
    try:
        t = datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None
    return t.strftime("%Y-%m-%dT%H%M%S")


class GfnJournal:
    def __init__(self, *, folder: Path, ask: Callable[[Optional[str], int], tuple], on: Callable[[], bool],
                 log: logging.Logger, notify: Optional[Callable[[str, Any], None]] = None,
                 clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time):
        """ask(day, from) -> (status_code, answer or None): one call to the site, day None for the site's today.
        on() -> whether to ask at all: the switch, and a pairing."""
        self.folder = Path(folder)
        self._ask = ask
        self._on = on
        self._log = log
        self._notify = notify or (lambda kind, detail: None)
        self._clock = clock
        self._wall = wall
        self.day: Optional[str] = None            # the day being read, as the site names it
        self.count = 0                            # the site's line count reached in that day
        self.file: Optional[Path] = None          # the file being written
        self.turned_at: Optional[float] = None    # the clock when the site's day was first seen past self.day
        self._paging = False                      # the last answer said more: the next ask carries on from the place
        self.seen: set = set()                    # digests of the lines in the files written lately
        self.loaded = False
        self.counts = {"asked": 0, "written": 0, "skipped": 0, "bad": 0, "files": 0}
        self.newest: Optional[str] = None         # the time on the newest line written
        self.asked_at: Optional[str] = None       # the site's own time on its last answer
        self.trouble: Optional[str] = None        # what the last round could not do, in words
        self.refused: Optional[str] = None        # what the pilot has to do: "pair", "unlinked" or "relink"
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ----- the thread -------------------------------------------------------------------------------------------------
    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="EDMC_Exiles GeForce Now", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout)

    def wake(self) -> None:
        """Ask now: the switch was just turned on."""
        self._wake.set()

    def fresh(self) -> bool:
        """Whether the newest line written is at most FRESH old: Frontier's copy trails the game by seconds, so a
        session still on writes lines well inside that."""
        try:
            t = datetime.strptime(str(self.newest), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        except (TypeError, ValueError):
            return False
        return self._wall() - t <= FRESH

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                wait = self.round()
            except Exception as e:   # never the thread's end: say it and try again later
                self.trouble = f"the download stopped on an error ({e.__class__.__name__})"
                self._log.warning(f"gfn: round failed: {e!r}")
                wait = QUIET
            self._notify("gfn", None)
            self._wake.wait(wait)
            self._wake.clear()

    # ----- the place reached, kept in the folder ----------------------------------------------------------------------
    def load(self) -> None:
        """The place reached and the digests of what was written, from the folder, so a restart of EDMC carries on."""
        self.loaded = True
        try:
            kept = json.loads((self.folder / STATE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        if isinstance(kept, dict):
            day = kept.get("day")
            self.day = day if isinstance(day, str) and len(day) == 10 else None
            try:
                self.count = max(0, int(kept.get("count") or 0)) if self.day else 0
            except (TypeError, ValueError):
                self.count = 0
            name = kept.get("file")
            if isinstance(name, str) and name and name == Path(name).name and (self.folder / name).is_file():
                self.file = self.folder / name
        cutoff = self._wall() - RECENT
        try:
            recent = [p for p in self.folder.glob("Journal.*.log") if p.is_file() and p.stat().st_mtime >= cutoff]
        except OSError:
            recent = []
        last = None
        for p in recent:
            try:
                with open(p, encoding="utf-8", errors="replace", newline="") as f:
                    for line in f:
                        line = line.rstrip("\r\n")
                        if line.strip():
                            self.seen.add(digest(line))
                            if p == self.file:
                                last = line
            except OSError:
                continue
        # the time on the last line written, so a pilot still in a session reads as in the game after EDMC restarts
        if last:
            try:
                stamp = json.loads(last).get("timestamp")
            except (ValueError, AttributeError):
                stamp = None
            if isinstance(stamp, str):
                self.newest = stamp

    def save(self) -> None:
        body = json.dumps({"day": self.day, "count": self.count, "file": self.file.name if self.file else None})
        tmp = self.folder / (STATE + ".tmp")
        try:
            tmp.write_text(body, encoding="utf-8")
            os.replace(tmp, self.folder / STATE)
        except OSError as e:
            self._log.info(f"gfn: the place reached was not kept ({e.__class__.__name__})")

    # ----- writing ----------------------------------------------------------------------------------------------------
    def write(self, lines: list) -> int:
        """The new lines, in order, into the journal files: a Fileheader opens a new file, every other line goes on the
        file being written. Lines already written, and lines that are not journal entries, are left out. Returns how
        many were written."""
        out = 0
        handle = None
        try:
            for raw in lines:
                if not isinstance(raw, str):
                    continue
                line = raw.rstrip("\r\n")
                if not line.strip():
                    continue
                d = digest(line)
                if d in self.seen:
                    self.counts["skipped"] += 1
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    entry = None
                if not isinstance(entry, dict) or not isinstance(entry.get("event"), str):
                    self.counts["bad"] += 1
                    continue
                stamp = entry.get("timestamp")
                if entry["event"] == "Fileheader" or self.file is None:
                    name = file_stamp(stamp) or datetime.fromtimestamp(self._wall(), timezone.utc).strftime("%Y-%m-%dT%H%M%S")
                    target = self.folder / FILE_NAME.format(stamp=name)
                    if target != self.file:
                        if handle:
                            handle.close()
                            handle = None
                        self.file = target
                        self.counts["files"] += 1
                if handle is None:
                    self.folder.mkdir(parents=True, exist_ok=True)
                    handle = open(self.file, "a", encoding="utf-8", newline="")
                handle.write(line + LINE_END)
                self.seen.add(d)
                out += 1
                if isinstance(stamp, str):
                    self.newest = stamp
        finally:
            if handle:
                handle.close()
        self.counts["written"] += out
        return out

    # ----- one round --------------------------------------------------------------------------------------------------
    def round(self) -> float:
        """One ask and what it brought. Returns the seconds until the next round."""
        if not self._on():
            return EVERY
        if not self.loaded:
            self.load()
        # a new round goes back OVERLAP lines; the next page of an answer that said more carries on from the place
        frm = (self.count if self._paging else max(0, self.count - OVERLAP)) if self.day else 0
        self._paging = False
        try:
            status, answer = self._ask(self.day, frm)
        except Exception as e:
            self.trouble = f"the ops site did not answer ({e.__class__.__name__})"
            return QUIET
        self.counts["asked"] += 1
        a = answer if isinstance(answer, dict) else {}
        if status in (401, 403):
            self.refused, self.trouble = "pair", "the ops site no longer knows this plugin. Pair again."
            return QUIET
        if status == 409:
            code = a.get("code")
            self.refused = code if code in ("unlinked", "relink") else "relink"
            self.trouble = str(a.get("error") or "Link Frontier on the ops site: Cmdr, then Settings.")
            return QUIET
        if status == 503:
            try:
                wait = float(a.get("retryIn") or BUSY_WAIT)
            except (TypeError, ValueError):
                wait = BUSY_WAIT
            return max(SOON, min(wait, QUIET))
        if status == 400 and self.day:
            # the day is no longer one the site reads: on to the site's today (a day's end carries on in the same file)
            today = a.get("today")
            self.day = today if isinstance(today, str) and len(today) == 10 else None
            self.count, self.turned_at = 0, None
            self.save()
            return SOON
        if status != 200 or not isinstance(answer, dict):
            # Frontier down, in maintenance or asking us to slow down: the site says so, and this waits five minutes
            self.trouble = str(a.get("error") or f"the ops site answered HTTP {status}")
            return QUIET
        self.refused = self.trouble = None
        self.asked_at = a.get("at") if isinstance(a.get("at"), str) else self.asked_at
        day, today = a.get("day"), a.get("today")
        if self.day is None and isinstance(day, str):
            self.day = day
        lines = a.get("lines") if isinstance(a.get("lines"), list) else []
        try:
            start = max(0, int(a.get("from") or 0))
        except (TypeError, ValueError):
            start = frm
        total = a.get("total")
        if isinstance(total, int) and not isinstance(total, bool) and total < frm:
            # Frontier's copy of the day is shorter than the place reached: read it again from its top (what was
            # written already is skipped)
            self.count = 0
            self.save()
            return SOON
        self.write(lines)
        self.count = start + len(lines)
        if a.get("more"):
            self._paging = True
            self.save()
            return SOON
        if isinstance(today, str) and self.day and today > self.day:
            # the day has turned at the site: on to the new day once Frontier has the old one whole, or after a wait
            if self.turned_at is None:
                self.turned_at = self._clock()
            if a.get("status") == 200 or self._clock() - self.turned_at >= TURN_WAIT:
                self.day, self.count, self.turned_at = today, 0, None
                self.save()
                return SOON
        self.save()
        return EVERY
