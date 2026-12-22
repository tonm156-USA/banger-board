"""What every sport shares: fetching, the saved copy, and refreshing in the background."""
import gzip
import json
import os
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAX_AGE = 15 * 60         # seconds before the data is refreshed
RETRY_AFTER_FAILURE = 60
ROSTER_MAX_AGE = 3 * 3600  # player stats change only after games, so these refresh less often
PARALLEL = 4              # be polite to the feeds' servers


def fetch_json(url, attempts=3):
    # Compressed replies are often a tenth of the size.
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=20) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return json.loads(body)
        except (OSError, ValueError) as e:
            permanent = (isinstance(e, urllib.error.HTTPError)
                         and e.code < 500 and e.code != 429)
            if permanent or attempt == attempts - 1:
                raise
            time.sleep(1 + 2 * attempt)


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, value):
    """Write to a temporary file first, so an interruption can't damage the copy."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


class BaseStore:
    """A sport fills in refresh() and make_view(), and load_extra() if it needs more."""
    source = ""   # named in the message shown when updates fail

    def __init__(self, folder, get):
        self.folder, self.get = Path(folder), get
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.saved = read_json(self.folder / "season.json", None)
        self.previous = []
        self.error = None
        self.next_try = 0
        self.progress = None   # [done, total] while extra history loads
        self.version = 0
        self.view = None
        self.roster = read_json(self.folder / "rosters.json", None)

    def previous_file(self):
        return self.folder / f'previous_{self.saved["previous_season"]}.json'

    # ---- what the page asks for ----
    def status(self):
        with self.lock:
            return {"version": self.version, "ready": self.view is not None,
                    "fetched": self.saved["fetched"] if self.saved else None,
                    "error": self.error, "penalties": self.progress}

    def payload(self):
        with self.lock:
            view = self.view
        return {"status": self.status(), **(view or {"games": [], "teams": []})}

    # ---- background work ----
    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        self.wake.set()

    def touch(self):
        """Called on each page request; refreshes only when the data is old."""
        if self.is_stale() and time.time() >= self.next_try:
            self.wake.set()

    def is_stale(self):
        return not self.saved or "tables" not in self.saved or time.time() - self.saved["fetched"] > MAX_AGE

    def run(self):
        while True:
            self.wake.wait()
            self.wake.clear()
            self.update()

    def update(self):
        try:
            if self.is_stale():
                self.refresh()
            self.load_extra()
            self.error = None
            self.update_rosters()
        except Exception as e:  # keep serving the saved copy whatever went wrong
            self.error = f"Could not reach the {self.source} feed."
            print(f"{self.source} update failed: {e!r}")
            if not isinstance(e, OSError):
                traceback.print_exc()
        finally:
            self.progress = None
            self.next_try = time.time() + RETRY_AFTER_FAILURE

    def keep(self, saved):
        """Save freshly fetched data and show it."""
        saved["tables"] = self.fresh_tables(saved)
        write_json(self.folder / "season.json", saved)
        with self.lock:
            if self.saved and self.saved["season"] != saved["season"]:
                self.previous = []
            self.saved = saved
        self.rebuild()

    def fresh_tables(self, saved):
        """Standings and leaders. If they fail, keep the last ones: the schedule matters more."""
        try:
            return self.tables(saved)
        except Exception as e:
            print(f"{self.source} standings and stats failed: {e!r}")
            return (self.saved or {}).get("tables")

    def tables(self, saved):
        return None

    # ---- team rosters, kept in their own file so the schedule stays quick to load ----
    def rosters(self, saved):
        return None

    def update_rosters(self):
        old = self.roster
        if old and old["season"] == self.saved["season"] and time.time() - old["fetched"] < ROSTER_MAX_AGE:
            return
        try:
            found = self.rosters(self.saved)
        except Exception as e:  # the schedule matters more, so this never stops it
            print(f"{self.source} rosters failed: {e!r}")
            return
        if found and found["teams"]:
            roster = {"fetched": time.time(), "season": self.saved["season"], **found}
            write_json(self.folder / "rosters.json", roster)
            self.roster = roster

    def roster_payload(self):
        return self.roster or {"teams": {}, "basis": None, "fetched": None}

    def rebuild(self):
        view = {**self.make_view(), "tables": (self.saved or {}).get("tables")}
        with self.lock:
            self.view = view
            self.version = time.time()  # unique even across restarts

    def refresh(self):
        raise NotImplementedError

    def load_extra(self):
        pass

    def make_view(self):
        raise NotImplementedError
