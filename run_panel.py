"""Exe giriş nöqtəsi: modem panelini açır (brauzerdə)."""
import sys
import urllib.request
from modemkit.server import make_server, serve


def selftest() -> int:
    """CI: server qalxıb səhifəni verirmi? (modem lazım deyil)"""
    import threading
    srv = make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    html = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read()
    srv.shutdown()
    ok = b"MODEM" in html
    print("selftest OK" if ok else "selftest FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(selftest() if "--selftest" in sys.argv else (serve() or 0))
