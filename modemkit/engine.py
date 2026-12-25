"""AT əmr mühərriki: porta qoşul, əmr göndər, cavabı oxu."""
from __future__ import annotations
import re
import threading
import time
from . import debuglog
import serial
import serial.tools.list_ports

# Son cavabdan sonra ^RSSI kimi kənar bildirişlər gələ bilər; onlar cavaba aid deyil
FINAL = re.compile(r"(?:^|\n)(OK|ERROR|\+CM[ES] ERROR:[^\n]*|COMMAND NOT SUPPORT)(?:\n+(?:\^|\+CUSD:|\+CMTI:|\+CLIP:|\+CRING:|\+CCWA:|RING|NO CARRIER)[^\n]*)*\s*$")
URC = ("+CUSD:", "+CMTI:", "+CLIP:", "+CRING:", "+CCWA:", "RING", "NO CARRIER", "^")
CUSD_LINE = re.compile(r"\+CUSD:[^\n]*")


def list_ports() -> list[tuple[str, str]]:
    return [(p.device, p.description) for p in serial.tools.list_ports.comports()]


class ATModem:
    def __init__(self, port: str, baudrate: int = 115200):
        self.ser = serial.Serial(port, baudrate, timeout=0.1, write_timeout=3)
        self.lock = threading.RLock()
        self.cusd: list[str] = []      # başqa əmrin arasında gələn USSD cavabları
        self.stin: list[str] = []      # SIM menyusu bildirişləri
        self.login_seq = 0             # giriş sayğacı: təkrarlanan ^STIN: 5 bir giriş sayılır
        self.login_at, self.login_over = -1e9, False
        self.auto_seq, self.auto_at = 0, -1e9   # avtomatik seçim hansı giriş üçün edilib
        self.sms_flag = False          # +CMTI: yeni SMS gəlib
        self.stk, self.stk_on = None, False
        self.ussd_more = False         # USSD menyusu cavab gözləyir
        self.stk_log: list[str] = []   # diaqnostika: SIM-dən gələn bütün STK sətirləri

    def capture(self, text: str) -> None:
        """Modemin özündən gələn bildirişləri itirmə."""
        self.cusd = (self.cusd + CUSD_LINE.findall(text))[-20:]
        self.stin = (self.stin + re.findall(r"\^STIN:[^\n]*", text))[-20:]
        for code in re.findall(r"\^STIN:\s*(\d+)", text):
            if code == "99":                       # SIM əməliyyatı bitdi
                self.login_over = True
            elif code == "5":
                now = time.monotonic()
                if self.login_over or now - self.login_at > 30:   # yeni giriş
                    self.login_seq, self.login_over = self.login_seq + 1, False
                self.login_at = now
        self.sms_flag = self.sms_flag or "+CMTI:" in text
        hits = re.findall(r"[+^](?:STIN|STRIL|STGI|STGR|STSF|CMTI|CDS|CMT)\b[^\n]*", text)
        if hits:
            now = time.strftime("%H:%M:%S")
            self.stk_log = (self.stk_log + [f"{now}  {h.strip()}" for h in hits])[-60:]

    def read_until(self, pattern: re.Pattern, timeout: float) -> str:
        """Nümunə (məs. OK/ERROR) görünənə və ya vaxt bitənə qədər oxu."""
        buf = b""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            buf += self.ser.read(self.ser.in_waiting or 1)
            text = buf.decode(errors="replace").replace("\r", "\n")
            if pattern.search(text):
                break
        text = buf.decode(errors="replace").replace("\r", "\n").strip()
        debuglog.rx(text)
        return text

    def send(self, cmd: str, timeout: float = 3.0) -> str:
        with self.lock:
            waiting = self.ser.read(self.ser.in_waiting) if self.ser.in_waiting else b""
            self.capture(waiting.decode(errors="replace").replace("\r", "\n"))
            debuglog.rx(waiting.decode(errors="replace"))
            self.ser.reset_input_buffer()
            debuglog.tx(cmd)
            self.ser.write((cmd + "\r").encode())
            text = self.read_until(FINAL, timeout)
            self.capture(text)
            end = FINAL.search(text)
            return text[:end.end(1)].strip() if end else text

    def ok(self, cmd: str) -> bool:
        return self.send(cmd).endswith("OK")

    def value(self, cmd: str) -> str:
        """Faydalı mətn; xəta olarsa boş sətir. Kənar bildirişlər (^RSSI və s.) atılır."""
        raw = self.send(cmd)
        if not raw.endswith("OK"):
            return ""
        name = re.match(r"AT([+^]\w+)", cmd)
        out = []
        for line in (l.strip() for l in raw.splitlines()):
            if not line or line in ("OK", cmd):
                continue
            if line.startswith(URC) and not (name and line.startswith(name.group(1))):
                continue
            out.append(line)
        return "\n".join(out)

    def close(self) -> None:
        self.ser.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
