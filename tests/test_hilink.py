"""Saxta HiLink serveri ilə sınaq: token birdəfəlikdir, xətalar XML-də gəlir."""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from modemkit import hilink


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, x):
        b = ('<?xml version="1.0" encoding="UTF-8"?>' + x).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def err(self, c): self.out(f"<error><code>{c}</code><message/></error>")
    def do_GET(self):
        s = self.server
        if self.path == "/api/webserver/SesTokInfo":
            s.tok += 1
            return self.out(f"<response><SesInfo>SessionID=abc</SesInfo><TokInfo>t{s.tok}</TokInfo></response>")
        if self.headers.get("Cookie") != "SessionID=abc": return self.err(125002)
        R = {"/api/device/information": "<DeviceName>E3531</DeviceName><Imei>123456789012345</Imei>",
             "/api/monitoring/status": "<SignalIcon>4</SignalIcon>",
             "/api/net/current-plmn": "<FullName>Test Op</FullName>",
             "/api/pin/status": "<SimState>257</SimState>",
             "/api/pin/simlock": "<SimLockEnable>1</SimLockEnable><SimLockRemainTimes>10</SimLockRemainTimes>"}
        self.out(f"<response>{R[self.path]}</response>") if self.path in R else self.err(100002)


@pytest.fixture
def srv():
    s = HTTPServer(("127.0.0.1", 0), H)
    s.tok = 0
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown(); s.server_close()


def test_report(srv):
    r = hilink.HiLink(f"127.0.0.1:{srv.server_port}").report()
    for x in ("E3531", "SIM hazırdır", "Test Op", "(4/5)", "Kilidli"):
        assert x in r


def test_offline():
    with pytest.raises(RuntimeError):
        hilink.HiLink("127.0.0.1:1").report()
