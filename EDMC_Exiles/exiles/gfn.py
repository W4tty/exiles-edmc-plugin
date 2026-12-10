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
the game keeps its own journals for good too.

Every commander (0.9.0, 2026-12-03): Frontier's link reads one account and every commander is an account of its own, so
a pilot with alts links each one on the ops site beside the main (Cmdr, Settings, Other commanders), and every answer of
the site lists the commanders linked. Each has its own place here (the day and the line reached, and the file being
written), kept in the folder's state file; the lines of all of them go into the one folder EDMC reads, each session in a
file of its own, as the game does on a PC that plays two accounts, and EDMC takes up the commander each session names.
With one commander linked it is asked once a minute, as before; with more, the one in the game (a line written in the
last FRESH, or the newest line of all) once a minute and the others every IDLE_EVERY, which keeps the asks down.

EDMC, and this plugin's own read, follow only the journal file made last, so a file opened for one commander while
another's session may still bring lines would leave those lines where nothing reads them. A new session therefore
waits (the switch hold, see _held): behind the session on now when it was played before it, and for the last lines
of the commander just left when the pilot changed commander."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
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
IDLE_EVERY = 300.0        # with more than one commander linked, one not in the game: every five minutes (0.9.0)
HOLD_MOST = 300.0         # the longest a new session waits for the last lines of the commander just left (0.9.0)
MAIN = "main"             # the site's name for the main link; asked with no cmdr, as a site from before knows no other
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


def stamp_seconds(stamp: Any) -> Optional[float]:
    """A journal time as seconds since 1970, or None."""
    try:
        return datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def day_after(day: Any, days: int = 1) -> Optional[str]:
    """The day this many days after a day of the site's (2026-12-09), or None for what is no day."""
    try:
        return (datetime.strptime(str(day), "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def is_day(value: Any) -> bool:
    return isinstance(value, str) and day_after(value, 0) == value


def new_place() -> dict:
    """One commander's place: the site's day being read and the line reached in it, the file being written, the wait
    after a day turned, an answer in pages, when it is asked next, its newest line and the event on its last one, what
    the site last refused, how many answers it gave, and the switch hold its new session is in."""
    return {"day": None, "count": 0, "file": None, "turned_at": None, "paging": False, "next_at": 0.0, "newest": None,
            "last": None, "refused": None, "trouble": None, "answers": 0, "hold": None}


def _main_field(name: str) -> property:
    """The main's place under the names 0.8.0 gave it (g.day, g.count, g.file, g.turned_at)."""
    return property(lambda self: self._main()[name], lambda self, value: self._main().__setitem__(name, value))


class GfnJournal:
    def __init__(self, *, folder: Path, ask: Callable[..., tuple], on: Callable[[], bool],
                 log: logging.Logger, notify: Optional[Callable[[str, Any], None]] = None,
                 clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time):
        """ask(day, from) -> (status_code, answer or None): one call to the site for the main, day None for the site's
        today; ask(day, from, cmdr) for another commander, by the id the site gave it. on() -> whether to ask at all:
        the switch, and a pairing."""
        self.folder = Path(folder)
        self._ask = ask
        self._on = on
        self._log = log
        self._notify = notify or (lambda kind, detail: None)
        self._clock = clock
        self._wall = wall
        self.places: dict = {MAIN: new_place()}   # a place per commander, by the site's id; the main is always here
        self.names: dict = {}                     # the commanders' names by id, as the site said them
        self.seen: set = set()                    # digests of the lines in the files written lately
        self.loaded = False
        self.counts = {"asked": 0, "written": 0, "skipped": 0, "bad": 0, "files": 0}
        self.newest: Optional[str] = None         # the time on the newest line written, of any commander
        self.asked_at: Optional[str] = None       # the site's own time on its last answer
        self.trouble: Optional[str] = None        # what the main's last round could not do, in words
        self.refused: Optional[str] = None        # what the pilot has to do: "pair", "unlinked" or "relink"
        self.alt_trouble: list = []               # [(name, words)]: another commander the pilot must see to (0.9.0)
        self._due_all = True                      # the next round asks every commander (the start, the switch)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None

    day = _main_field("day")
    count = _main_field("count")
    file = _main_field("file")
    turned_at = _main_field("turned_at")

    def _main(self) -> dict:
        place = self.places.get(MAIN)
        if place is None:
            place = self.places[MAIN] = new_place()
        return place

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
        """Ask now: the switch was just turned on. Every commander is asked at the next round."""
        self._due_all = True
        self._wake.set()

    def fresh(self) -> bool:
        """Whether the newest line written is at most FRESH old: Frontier's copy trails the game by seconds, so a
        session still on writes lines well inside that."""
        t = stamp_seconds(self.newest)
        return t is not None and self._wall() - t <= FRESH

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

    # ----- the places reached, kept in the folder ---------------------------------------------------------------------
    def load(self) -> None:
        """The places reached and the digests of what was written, from the folder, so a restart of EDMC carries on. A
        state file from before 0.9.0 holds the main's place alone."""
        self.loaded = True
        try:
            kept = json.loads((self.folder / STATE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        if not isinstance(kept, dict):
            kept = {}
        raw = kept.get("places") if isinstance(kept.get("places"), dict) else {MAIN: kept}
        for cid, p in raw.items():
            if not isinstance(cid, str) or not cid or not isinstance(p, dict):
                continue
            place = self.places.get(cid) or self.places.setdefault(cid, new_place())
            day = p.get("day")
            place["day"] = day if isinstance(day, str) and len(day) == 10 else None
            try:
                place["count"] = max(0, int(p.get("count") or 0)) if place["day"] else 0
            except (TypeError, ValueError):
                place["count"] = 0
            name = p.get("file")
            if isinstance(name, str) and name and name == Path(name).name and (self.folder / name).is_file():
                place["file"] = self.folder / name
            if isinstance(p.get("cmdr"), str) and p["cmdr"]:
                self.names[cid] = p["cmdr"]
        cutoff = self._wall() - RECENT
        try:
            recent = [p for p in self.folder.glob("Journal.*.log") if p.is_file() and p.stat().st_mtime >= cutoff]
        except OSError:
            recent = []
        being_written = {place["file"]: place for place in self.places.values() if place["file"]}
        for p in recent:
            last = None
            try:
                with open(p, encoding="utf-8", errors="replace", newline="") as f:
                    for line in f:
                        line = line.rstrip("\r\n")
                        if line.strip():
                            self.seen.add(digest(line))
                            last = line
            except OSError:
                continue
            # the time and the event on the last line of a file being written, so a pilot still in a session reads as
            # in the game after EDMC restarts, and a session that ended says so to the switch hold
            place = being_written.get(p)
            if place is not None and last:
                try:
                    e = json.loads(last)
                except ValueError:
                    e = None
                e = e if isinstance(e, dict) else {}
                if isinstance(e.get("timestamp"), str):
                    place["newest"] = e["timestamp"]
                if isinstance(e.get("event"), str):
                    place["last"] = e["event"]
        self.newest = max([pl["newest"] for pl in self.places.values() if pl["newest"]] + ([self.newest] if self.newest else []), default=None)

    def save(self) -> None:
        main = self._main()
        places = {cid: {"day": p["day"], "count": p["count"], "file": p["file"].name if p["file"] else None,
                        **({"cmdr": self.names[cid]} if self.names.get(cid) else {})} for cid, p in self.places.items()}
        # the main's place at the top as well, as 0.8.0 kept it: a plugin from before that reads this file carries on
        body = json.dumps({"v": 2, "day": main["day"], "count": main["count"], "file": main["file"].name if main["file"] else None,
                           "places": places})
        tmp = self.folder / (STATE + ".tmp")
        try:
            tmp.write_text(body, encoding="utf-8")
            os.replace(tmp, self.folder / STATE)
        except OSError as e:
            self._log.info(f"gfn: the place reached was not kept ({e.__class__.__name__})")

    # ----- writing ----------------------------------------------------------------------------------------------------
    def write(self, lines: list, place: Optional[dict] = None) -> int:
        """A commander's new lines (the main's when none is named), in order, into the journal files: a Fileheader opens
        a new file, every other line goes on the file that commander is writing. Lines already written, and lines that
        are not journal entries, are left out. Returns how many were written."""
        place = self._main() if place is None else place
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
                if entry["event"] == "Fileheader" or place["file"] is None:
                    name = file_stamp(stamp) or datetime.fromtimestamp(self._wall(), timezone.utc).strftime("%Y-%m-%dT%H%M%S")
                    target = self.folder / FILE_NAME.format(stamp=name)
                    if target != place["file"]:
                        if handle:
                            handle.close()
                            handle = None
                        place["file"] = target
                        self.counts["files"] += 1
                if handle is None:
                    self.folder.mkdir(parents=True, exist_ok=True)
                    handle = open(place["file"], "a", encoding="utf-8", newline="")
                handle.write(line + LINE_END)
                self.seen.add(d)
                out += 1
                place["last"] = entry["event"]
                if isinstance(stamp, str):
                    place["newest"] = stamp
                    if not self.newest or stamp > self.newest:
                        self.newest = stamp
        finally:
            if handle:
                handle.close()
        self.counts["written"] += out
        return out

    # ----- the commanders the site lists ------------------------------------------------------------------------------
    def learn(self, cmdrs: Any) -> None:
        """The commanders the site says are linked (0.9.0): a new one gets a place and is asked at the next round; one no
        longer listed loses its place (its files stay). A site from before lists none: the places stay as they are."""
        if not isinstance(cmdrs, list):
            return
        ids = []
        for c in cmdrs:
            if isinstance(c, dict) and isinstance(c.get("id"), str) and c["id"]:
                ids.append(c["id"])
                if isinstance(c.get("cmdr"), str) and c["cmdr"]:
                    self.names[c["id"]] = c["cmdr"]
        for cid in ids:
            if cid not in self.places:
                self.places[cid] = new_place()
        for cid in [c for c in self.places if c != MAIN and c not in ids]:
            self.forget(cid)

    def forget(self, cid: str) -> None:
        """Another commander taken off on the site: its place goes, its files stay."""
        if cid == MAIN or cid not in self.places:
            return
        del self.places[cid]
        self.names.pop(cid, None)
        self.save()

    def pace(self, cid: str) -> float:
        """How soon a commander is asked again after an answer with nothing more to read: once a minute while it is the
        only one, or in the game (a line in the last FRESH, or the newest line of all); every IDLE_EVERY otherwise. With
        nothing written yet the main is the one in the game."""
        if len(self.places) <= 1:
            return EVERY
        mine = (self.places.get(cid) or {}).get("newest")
        newest = max((p["newest"] for p in self.places.values() if p["newest"]), default=None)
        if newest is None:
            return EVERY if cid == MAIN else IDLE_EVERY
        t = stamp_seconds(mine)
        if mine and (mine == newest or (t is not None and self._wall() - t <= FRESH)):
            return EVERY
        return IDLE_EVERY

    def _sum_up(self) -> None:
        """What the panel says: the main's trouble and refusal as before, and each other commander that needs the pilot."""
        main = self._main()
        self.trouble, self.refused = main["trouble"], main["refused"]
        self.alt_trouble = [(self.names.get(cid) or "another commander", p["trouble"])
                            for cid, p in self.places.items() if cid != MAIN and p["trouble"]]

    # ----- the switch hold (0.9.0) -------------------------------------------------------------------------------------
    def _opens_file(self, place: dict, lines: list) -> tuple:
        """(where, time) of the first of these lines that write() would open a new file for: a Fileheader not written
        yet, or the first new line of a commander with no file. (None, None) when they all go on the file it has."""
        for i, raw in enumerate(lines):
            if not isinstance(raw, str):
                continue
            line = raw.rstrip("\r\n")
            if not line.strip() or digest(line) in self.seen:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict) or not isinstance(entry.get("event"), str):
                continue
            if entry["event"] == "Fileheader" or place["file"] is None:
                return i, entry.get("timestamp")
        return None, None

    def _held(self, cid: str, place: dict, lines: list) -> Optional[int]:
        """Where this commander's new lines stop for now, or None to write them all.

        EDMC, and this plugin's own read, follow only the journal file made last. So a new session of this commander
        waits while the commander written last has a session on (a line within FRESH, and no Shutdown yet): its file
        must stay the one EDMC reads until its lines are all in. A session that began before that commander's newest
        line (played earlier, coming in late) waits until that session ends. One that began after it (the pilot changed
        commander) waits only for the last lines of the one left: that one is asked at once, and the wait ends at its
        Shutdown, once it has answered twice since (past the site's 45 second copy), when it cannot be read, or after
        HOLD_MOST. With one commander linked nothing ever waits."""
        at, stamp = self._opens_file(place, lines) if len(self.places) > 1 else (None, None)
        others = [(p["newest"], c) for c, p in self.places.items() if c != cid and p["newest"]]
        if at is None or not others:
            place["hold"] = None
            return None
        newest, owner = max(others)
        other = self.places[owner]
        t_other = stamp_seconds(newest)
        if ((place["newest"] and place["newest"] >= newest) or other["last"] == "Shutdown"
                or t_other is None or self._wall() - t_other > FRESH):
            place["hold"] = None            # this one was written last, or the other's session is over
            return None
        now = self._clock()
        hold = place["hold"]
        if not hold or hold["by"] != owner:
            hold = place["hold"] = {"by": owner, "since": now, "answers": other["answers"], "switch": True}
            other["next_at"] = min(other["next_at"], now)       # the one left is asked at the next round
        t_mine = stamp_seconds(stamp)
        hold["switch"] = t_mine is None or t_mine >= t_other
        if not hold["switch"]:
            return at                       # played before the session on now: after that session ends
        if other["answers"] - hold["answers"] >= 2 or other["trouble"] or now - hold["since"] >= HOLD_MOST:
            place["hold"] = None
            return None
        return at

    # ----- one round --------------------------------------------------------------------------------------------------
    def round(self) -> float:
        """One ask of each commander that is due (more for an answer in pages), and what they brought. Returns the
        seconds until the next one is due."""
        if not self._on():
            return EVERY
        if not self.loaded:
            self.load()
        now = self._clock()
        due_all, self._due_all = self._due_all, False
        for cid in list(self.places):
            place = self.places.get(cid)
            if place is None:   # taken off by an answer earlier in this round
                continue
            if due_all or place["next_at"] <= now:
                wait = self._round_one(cid, place)
                if self.places.get(cid) is place:
                    place["next_at"] = now + wait   # from the round's start, so one commander waits just what it asked
        self._sum_up()
        return max(1.0, min(p["next_at"] for p in self.places.values()) - now)

    def _round_one(self, cid: str, place: dict) -> float:
        """One ask for one commander and what it brought. Returns the seconds until that commander is asked again."""
        # a new round goes back OVERLAP lines; the next page of an answer that said more carries on from the place
        frm = (place["count"] if place["paging"] else max(0, place["count"] - OVERLAP)) if place["day"] else 0
        place["paging"] = False
        try:
            status, answer = self._ask(place["day"], frm) if cid == MAIN else self._ask(place["day"], frm, cid)
        except Exception as e:
            place["trouble"] = f"the ops site did not answer ({e.__class__.__name__})"
            return QUIET
        self.counts["asked"] += 1
        a = answer if isinstance(answer, dict) else {}
        self.learn(a.get("cmdrs"))
        if status in (401, 403):
            place["refused"], place["trouble"] = "pair", "the ops site no longer knows this plugin. Pair again."
            return QUIET
        if status == 404 and cid != MAIN and a.get("code") == "gone":
            # taken off on the site since the list was read
            self.forget(cid)
            return QUIET
        if status == 409:
            code = a.get("code")
            place["refused"] = code if code in ("unlinked", "relink") else "relink"
            place["trouble"] = str(a.get("error") or "Link Frontier on the ops site: Cmdr, then Settings.")
            return QUIET
        if status == 503:
            try:
                wait = float(a.get("retryIn") or BUSY_WAIT)
            except (TypeError, ValueError):
                wait = BUSY_WAIT
            return max(SOON, min(wait, QUIET))
        if status == 400 and place["day"]:
            # the day is no longer one the site reads: on to the oldest one it does (0.10.1: the days Frontier keeps,
            # about 25; a site from before reads today and yesterday and says only its today), else to its today. A
            # day's end carries on in the same file.
            today = a.get("today") if is_day(a.get("today")) else None
            oldest = a.get("oldest") if is_day(a.get("oldest")) else day_after(today, -1)
            place["day"] = oldest if today and oldest and place["day"] < oldest <= today else today
            place["count"], place["turned_at"] = 0, None
            self.save()
            return SOON
        if status != 200 or not isinstance(answer, dict):
            # Frontier down, in maintenance or asking us to slow down: the site says so, and this waits five minutes
            place["trouble"] = str(a.get("error") or f"the ops site answered HTTP {status}")
            return QUIET
        place["refused"] = place["trouble"] = None
        place["answers"] += 1
        self.asked_at = a.get("at") if isinstance(a.get("at"), str) else self.asked_at
        day, today = a.get("day"), a.get("today")
        if place["day"] is None and isinstance(day, str):
            place["day"] = day
        lines = a.get("lines") if isinstance(a.get("lines"), list) else []
        try:
            start = max(0, int(a.get("from") or 0))
        except (TypeError, ValueError):
            start = frm
        total = a.get("total")
        if isinstance(total, int) and not isinstance(total, bool) and total < frm:
            # Frontier's copy of the day is shorter than the place reached: read it again from its top (what was
            # written already is skipped)
            place["count"] = 0
            self.save()
            return SOON
        cut = self._held(cid, place, lines)
        if cut is not None:
            # the switch hold: what comes before the new session is written, the session itself is asked again
            self.write(lines[:cut], place)
            place["count"] = start + cut
            self.save()
            return EVERY if place["hold"]["switch"] else self.pace(cid)
        self.write(lines, place)
        place["count"] = start + len(lines)
        if a.get("more"):
            place["paging"] = True
            self.save()
            return SOON
        if is_day(today) and place["day"] and today > place["day"]:
            # the day has turned at the site: on to the next day, a day at a time (0.10.1). Straight to today, as until
            # then, left out every day between: the days Frontier could not be read (9 Dec 2026, its companion service
            # gone for a day and more), and with them the play of every commander that was not the main, which only this
            # reads. From yesterday, once Frontier has it whole or after a wait; from a day before that at once: Frontier's
            # copy of it is all there will be.
            later = min(day_after(place["day"]) or today, today)
            if place["turned_at"] is None:
                place["turned_at"] = self._clock()
            if a.get("status") == 200 or later < today or self._clock() - place["turned_at"] >= TURN_WAIT:
                place["day"], place["count"], place["turned_at"] = later, 0, None
                self.save()
                return SOON
        self.save()
        return self.pace(cid)
