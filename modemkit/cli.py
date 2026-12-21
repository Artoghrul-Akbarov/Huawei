"""Komanda sətri: portları göstər və ya bir modemə qoşulub məlumat ver."""
from __future__ import annotations
import argparse
from .device import ports, open_modem
from .server import serve


def main() -> None:
    ap = argparse.ArgumentParser(description="Huawei modem aləti")
    ap.add_argument("--panel", action="store_true", help="brauzer panelini aç")
    ap.add_argument("--port", default="auto", help="COM portu, 'auto' və ya 'hilink'")
    args = ap.parse_args()
    if args.panel:
        return serve()
    if args.port == "list":
        for p in ports():
            print(f"{p['id']:10} {p['name']}")
        return
    m, snap = open_modem(args.port)
    try:
        for k, v in snap.items():
            print(f"{k:12}: {v}")
    finally:
        m.close()


if __name__ == "__main__":
    main()
