"""Starts the app. Run: python server.py [--open] [--port 8087] [--local-only]"""
import argparse
import gzip
import json
import os
import socket
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import qr
from baseball_data import BaseballStore
from football_data import FootballStore
from nhl_data import Store
from soccer_data import soccer_stores
from wjc_data import WJCStore
from store import ROOT

# The only files that can ever be served.
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icons/180.png": ("icons/180.png", "image/png"),
    "/icons/192.png": ("icons/192.png", "image/png"),
    "/icons/512.png": ("icons/512.png", "image/png"),
}


def phone_info(address, port):
    """The address a phone should open, and its QR code."""
    url = f"http://{address}:{port}/" if address else None
    return {"url": url, "code": qr.phone_code(url) if url else None}


class Handler(BaseHTTPRequestHandler):
    stores = {}
    phones_allowed = True

    def do_GET(self):
        path = self.path.partition("?")[0]
        sport = path.removeprefix("/data/").removesuffix(".json").removesuffix("-status").removesuffix("-rosters")
        if sport in self.stores and path in (f"/data/{sport}.json", f"/data/{sport}-status.json", f"/data/{sport}-rosters.json"):
            store = self.stores[sport]
            store.touch()
            data = (store.status() if path.endswith("-status.json")
                    else store.roster_payload() if path.endswith("-rosters.json") else store.payload())
            self.reply(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")
        elif path == "/phone.json":
            # Looked up each time, because the PC's address can change.
            address = home_address() if self.phones_allowed else None
            info = phone_info(address, self.server.server_port)
            self.reply(json.dumps(info).encode(), "application/json; charset=utf-8")
        elif path in FILES:
            name, kind = FILES[path]
            self.reply((ROOT / "static" / name).read_bytes(), kind)
        else:
            self.send_error(404)

    def reply(self, body, kind):
        zipped = "gzip" in self.headers.get("Accept-Encoding", "")
        if zipped:
            body = gzip.compress(body, 5)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # On Windows, address reuse would let two copies share one port.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Phones often drop a connection when you leave the page or they sleep.
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


def home_address():
    """This PC's address on the home network (no data is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8087)
    p.add_argument("--open", action="store_true", help="open the browser")
    p.add_argument("--local-only", action="store_true", help="don't allow phones to connect")
    args = p.parse_args()
    url = f"http://127.0.0.1:{args.port}/"
    try:
        server = Server(("127.0.0.1" if args.local_only else "0.0.0.0", args.port), Handler)
    except OSError:
        print(f"Port {args.port} is in use. The app is probably already running: {url}")
        if args.open:
            webbrowser.open(url)
        return
    Handler.phones_allowed = not args.local_only
    Handler.stores = {"hockey": Store(), "wjc": WJCStore(), **soccer_stores(), "baseball": BaseballStore(), "football": FootballStore()}
    for store in Handler.stores.values():
        store.start()
    print(f"Banger Board is running.\n  On this PC:  {url}")
    address = None if args.local_only else home_address()
    if address:
        print(f"  On a phone:  http://{address}:{args.port}/  (same Wi-Fi)")
    print("Keep this window open. Press Ctrl+C or close it to stop.", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
