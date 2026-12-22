import contextlib
import io
import socket
import struct
import sys
import threading
import time
import unittest
import urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import qr
import server


class Phone(unittest.TestCase):
    def test_address_and_code(self):
        info = server.phone_info("192.168.1.20", 8087)
        self.assertEqual(info["url"], "http://192.168.1.20:8087/")
        self.assertEqual(info["code"], qr.make(info["url"] + "#app"))
        self.assertEqual({len(row) for row in info["code"]}, {29})

    def test_no_network_or_local_only(self):
        self.assertEqual(server.phone_info(None, 8087), {"url": None, "code": None})

    def test_error_correction_is_valid(self):
        # A correct block is divisible by the generator: zero at each of its roots.
        for text, level in (("http://255.255.255.255:65535/", "M"),
                            ("https://example-user.github.io/banger-board/#app", "L")):
            self.assertEqual(qr.level_for(text), level)
            block, root = qr.encode(text), 1
            self.assertEqual(len(block), 70)
            for _ in range(qr.LEVELS[level][1]):
                value = 0
                for byte in block:
                    value = qr.multiply(value, root) ^ byte
                self.assertEqual(value, 0)
                root = qr.multiply(root, 2)

    def test_long_address_drops_the_marker_then_the_code(self):
        self.assertEqual(qr.phone_code("x" * 49), qr.make("x" * 49 + "#app"))
        self.assertEqual(qr.phone_code("x" * 50), qr.make("x" * 50))
        self.assertIsNone(qr.phone_code("x" * 54))

    def test_too_long(self):
        self.assertEqual(qr.level_for("x" * 42), "M")
        self.assertEqual(qr.level_for("x" * 43), "L")
        qr.encode("x" * 53)
        with self.assertRaises(ValueError):
            qr.encode("x" * 54)


class DroppedConnections(unittest.TestCase):
    def setUp(self):
        self.app = server.Server(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)

    def test_dropped_connection_is_quiet_and_app_keeps_working(self):
        seen = []
        original = self.app.handle_error
        self.app.handle_error = lambda *a: (original(*a), seen.append(type(sys.exception())))
        with contextlib.redirect_stderr(io.StringIO()) as log:
            s = socket.create_connection(self.app.server_address)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
            time.sleep(0.1)
            s.close()  # resets the connection, as a phone does
            for _ in range(50):
                if seen:
                    break
                time.sleep(0.05)
        self.assertEqual(seen, [ConnectionResetError])
        self.assertEqual(log.getvalue(), "")
        with urllib.request.urlopen(f"http://127.0.0.1:{self.app.server_port}/") as r:
            self.assertEqual(r.status, 200)

    def test_real_errors_still_show(self):
        with contextlib.redirect_stderr(io.StringIO()) as log:
            try:
                raise ValueError("a real problem")
            except ValueError:
                self.app.handle_error(None, ("127.0.0.1", 1))
        self.assertIn("a real problem", log.getvalue())


if __name__ == "__main__":
    unittest.main()
