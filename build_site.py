"""Builds the website version into site/. Run: python build_site.py

The website is the same page with the data saved as files, so it needs no server.
Set SITE_URL to its address to include a QR code for it.
"""
import json
import os
import shutil
import sys

import qr
from baseball_data import BaseballStore
from football_data import FootballStore
from nhl_data import Store
from soccer_data import soccer_stores
from wjc_data import WJCStore
from store import ROOT, write_json

SITE = ROOT / "site"
# Short tournaments: if their feed fails, publish the rest rather than nothing.
OPTIONAL = {"wjc"}


def phone_file(url):
    """The address and QR code behind the "Use on phone" button."""
    if not url:
        return {"url": None, "code": None, "hosted": True}
    url = url.rstrip("/") + "/"
    return {"url": url, "code": qr.phone_code(url), "hosted": True}


def build(stores, site=SITE, url=None):
    for sport, store in stores.items():
        store.update()
        if not store.status()["ready"]:
            if sport in OPTIONAL:
                print(f"No {sport} data; building the rest.")
                continue
            # Stop here, so the website already online stays as it is.
            raise SystemExit(f"No {sport} data, so nothing was built.")
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(ROOT / "static", site)
    page = (site / "index.html").read_text(encoding="utf-8")
    if page.count('<html lang="en">') != 1:
        raise SystemExit("index.html has changed: can't mark it as the website version.")
    (site / "index.html").write_text(page.replace('<html lang="en">', '<html lang="en" data-hosted>'),
                                     encoding="utf-8")
    for sport, store in stores.items():
        write_json(site / "data" / f"{sport}.json", store.payload())
        write_json(site / "data" / f"{sport}-status.json", store.status())
        write_json(site / "data" / f"{sport}-rosters.json", store.roster_payload())
        print(f'{sport}: {len(store.payload()["games"])} games, error: {store.error}')
    write_json(site / "phone.json", phone_file(url))
    print(f"Built {site}")


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    build({"hockey": Store(), "wjc": WJCStore(), **soccer_stores(), "baseball": BaseballStore(), "football": FootballStore()}, url=os.environ.get("SITE_URL"))
