"""Debug jurnalı: AT sətirləri (millisaniyə ilə) və istifadəçinin toxunuşları.

Yaddaşda saxlanır, yalnız istifadəçi istəyəndə fayla yazılır. PIN, telefon nömrəsi,
SMS/kontakt/USSD mətni jurnala düşməzdən ƏVVƏL gizlədilir: tanınmayan sətir göstərilmir.
"""
from __future__ import annotations
import collections
import os
import re
import subprocess
import sys
import time
from pathlib import Path

FLAG = Path(os.environ.get("APPDATA") or Path.home()) / "HuaweiModem" / "debug.on"
lines: collections.deque = collections.deque(maxlen=20000)
on = FLAG.exists()

_SAFE = re.compile(r"(?:(?:OK|ERROR|NO CARRIER|BUSY|NO ANSWER|RING|>)$|\+CM[ES] ERROR:|[+^][A-Z]+[0-9]?:)")
_BODY = re.compile(r"(\+CMGL|\+CMGR|\+CPBR|\+CPBF|\+CUSD|\+CMT|\+CDS|\+CNUM):")
_CALLER = re.compile(r"(\+CLIP|\+CLCC|\+CCWA|\+COLP|\+CCFC|\+CSCA):")
_SECRET_CMD = re.compile(r"(AT\+CPIN|AT\+CPIN2|AT\+CLCK|AT\+CPWD|AT\^CARDLOCK|AT\+CPBW|AT\+CPBF|AT\+CCFC|AT\+CMGS|AT\+CMGW|AT\+CUSD|AT\+VTS|AT\^DTMF|AT\+CSCA)\s*=", re.I)


def _number(text: str) -> bool:
    return bool(re.search(r"\d{7,}", re.sub(r"[ \-().]", "", text)))


def _token(t: re.Match) -> str:
    s = t[0]
    if len(s) % 2 == 0 and re.fullmatch(r"[0-9A-Fa-f]+", s):
        b = bytes.fromhex(s)
        if len(s) % 4 == 0 and re.match(r"0[0-4]", s):                  # UCS2
            text = b.decode("utf-16-be", "replace")
            if all(" " <= c <= "\u04ff" or c in "\r\n" for c in text):
                return "<nömrə>" if _number(text) else f"{s}«{text}»"
        elif b[0] == 0x80:                                              # SIM UCS2
            if _number(b[1:].decode("utf-16-be", "replace")):
                return "<nömrə>"
        elif re.search("[A-Fa-f]", s) and all(31 < c < 127 or c in (10, 13) for c in b):   # GSM mətni
            text = b.decode("ascii")
            return "<nömrə>" if _number(text) else f"{s}«{text}»"
    return "<nömrə>" if re.search(r"\d{7,}", s) else s


def mask_values(s: str) -> str:
    # bir keçid: hex sətrin içindəki rəqəmlər ayrıca "nömrə" sayılmasın
    return re.sub(r"[0-9A-Fa-f]{7,}|\+?\d[\d \-()]{5,}\d",
                  lambda m: _token(m) if re.fullmatch(r"[0-9A-Fa-f]+", m[0]) else
                  ("<nömrə>" if _number(m[0]) else m[0]), s)


def mask_tx(cmd: str) -> str:
    cmd = cmd.strip()
    if m := re.match(r"(AT\^STGR=\d+,\d+,\d+)(,.*)?$", cmd, re.I):
        rest = m[2] or ""
        return m[1] + (",****" if '"' in rest else rest)                # "..." = daxil edilən dəyər (PIN)
    if re.match(r"ATD", cmd, re.I):
        return "ATD<nömrə>"
    if m := _SECRET_CMD.match(cmd):
        return m[1] + "=<gizli>"
    if not cmd.upper().startswith("AT"):
        return f"<gizlədildi {len(cmd)} simvol>"
    return mask_values(cmd)


def mask_rx(line: str) -> str:
    if line.upper().startswith("AT"):
        return mask_tx(line)
    if m := _BODY.match(line):
        return m[1] + ": <gizlədildi>"
    if m := _CALLER.match(line):
        return mask_values(re.sub(r'"[^"]*"', '"<gizli>"', line))
    if not _SAFE.match(line):
        return f"<gizlədildi {len(line)} simvol>"
    return mask_values(line)


def add(tag: str, text: str) -> None:
    if on:
        t = time.time()
        lines.append(f"{time.strftime('%H:%M:%S', time.localtime(t))}.{int(t % 1 * 1000):03d} {tag} {text}")


def tx(cmd: str) -> None:
    if on:
        add(">>", mask_tx(cmd))


def rx(text: str) -> None:
    if on:
        for line in text.replace("\r", "\n").split("\n"):
            if line.strip():
                add("<<", mask_rx(line.strip()))


def set_on(value: bool) -> None:
    global on
    if value and not on:
        lines.clear()
    on = bool(value)
    try:
        if on:
            FLAG.parent.mkdir(parents=True, exist_ok=True)
            FLAG.write_text("1")
        else:
            FLAG.unlink(missing_ok=True)
    except OSError:
        pass
    add("--", "jurnal açıldı")


def status() -> dict:
    return {"on": on, "count": len(lines)}


def save() -> dict:
    if not lines:
        raise RuntimeError("Jurnal boşdur")
    folder = Path.home() / "Downloads"
    if not folder.is_dir():
        folder = Path.home()
    path = folder / time.strftime("modem-jurnal-%Y%m%d-%H%M%S.txt")
    path.write_text("\n".join(list(lines)) + "\n", "utf-8")
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer", "/select,", str(path)])
    return {"path": str(path)}
