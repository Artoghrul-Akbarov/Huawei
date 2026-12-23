"""SMS oxu/göndər (mətn rejimi, UCS2) və USSD sorğuları."""
from __future__ import annotations
import re
from .engine import ATModem, FINAL

HEX = re.compile(r"(?:[0-9A-Fa-f]{2})+")


def enc(s: str) -> str:
    return s.encode("utf-16-be").hex().upper()


def dec(s: str) -> str:
    """UCS2 hex -> mətn; hex deyilsə olduğu kimi qaytar."""
    if len(s) % 4 == 0 and HEX.fullmatch(s):
        return bytes.fromhex(s).decode("utf-16-be", errors="replace")
    return s


def _setup(m: ATModem) -> bool:
    if not m.ok("AT+CMGF=1"):
        raise RuntimeError("Modem SMS mətn rejimini dəstəkləmir")
    return m.ok('AT+CSCS="UCS2"')


def read_sms(m: ATModem) -> list[dict]:
    with m.lock:
        ucs2 = _setup(m)
        raw = m.send('AT+CMGL="ALL"', timeout=15)
    if not raw.endswith("OK"):
        raise RuntimeError("SMS siyahısı oxunmadı")
    conv = dec if ucs2 else (lambda s: s)
    out: list[dict] = []
    for line in raw.splitlines()[:-1]:
        h = re.match(r'\+CMGL:\s*(\d+),"([^"]*)","([^"]*)",[^,]*,"([^"]*)"', line)
        if h:
            out.append({"index": int(h[1]), "state": h[2], "sender": conv(h[3]),
                        "time": h[4], "text": ""})
        elif out and line.strip() and not line.startswith("^"):
            out[-1]["text"] += ("\n" if out[-1]["text"] else "") + conv(line.strip())
    return out


def delete_one(m: ATModem, index: int) -> bool:
    return m.send(f"AT+CMGD={int(index)}", 10).endswith("OK")


def delete_listed(modem, items: list[dict]) -> dict:
    """Yalnız göstərilən mesajları silir. Yaddaş yeri (index) sonradan yeni SMS-ə
    verilə bilər, ona görə silməzdən əvvəl mesajın həmin mesaj olduğu yoxlanır."""
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        raise ValueError("Silinəcək mesaj seçilməyib")
    key = lambda s: tuple(str(s.get(k, "")) for k in ("index", "sender", "time", "text"))
    wanted = {key(i) for i in items}
    for s in modem.read_sms():
        if key(s) in wanted:
            modem.delete_index(s["index"])
    left = modem.read_sms()          # nəticəni modemin özündən yoxla
    failed = sum(key(s) in wanted for s in left)
    return {"failed": failed, "messages": left}


def send_sms(m: ATModem, number: str, text: str) -> None:
    if not re.fullmatch(r"\+?\d{3,15}", number):
        raise ValueError("Nömrə düzgün deyil (məs. +994501234567)")
    if not text or len(enc(text)) > 280:
        raise ValueError("Mətn 1-70 simvol olmalıdır")
    with m.lock:
        if not _setup(m) or not m.ok("AT+CSMP=17,167,0,8"):
            raise RuntimeError("Modem Unicode SMS göndərməni dəstəkləmir")
        m.ser.reset_input_buffer()
        m.ser.write(f'AT+CMGS="{enc(number)}"\r'.encode())
        if ">" not in m.read_until(re.compile(r">|ERROR"), 5):
            raise RuntimeError("Modem SMS-i qəbul etmədi")
        m.ser.write(enc(text).encode() + b"\x1a")
        resp = m.read_until(FINAL, 60)
    if "+CMGS:" not in resp:
        raise RuntimeError("SMS göndərilmədi")


def pack7(s: str) -> str:
    n = sum((ord(c) & 0x7F) << (7 * i) for i, c in enumerate(s))
    return n.to_bytes((7 * len(s) + 7) // 8, "little").hex().upper()


def unpack7(h: str) -> str:
    b = bytes.fromhex(h)
    n = int.from_bytes(b, "little")
    return "".join(chr((n >> (7 * i)) & 0x7F) for i in range(len(b) * 8 // 7)).rstrip("\r\0")


def ussd(m: ATModem, code: str) -> str:
    if not re.fullmatch(r"[*#0-9]+", code):
        raise ValueError("USSD kodu yalnız * # və rəqəmlərdən ibarət olmalıdır")
    done = re.compile(r'\+CUSD:[^\n]*\n|ERROR')
    with m.lock:
        m.send('AT+CSCS="GSM"')
        # Bir çox Huawei modem kodu 7-bit qablaşdırılmış hex kimi gözləyir.
        for form in (pack7(code), code):
            m.ser.reset_input_buffer()
            m.ser.write(f'AT+CUSD=1,"{form}",15\r'.encode())
            r = re.search(r'\+CUSD:\s*\d+(?:,"([^"]*)"(?:,(\d+))?)?', m.read_until(done, 20))
            if r and r[1]:
                body, dcs = r[1], int(r[2] or 15)
                if not HEX.fullmatch(body):
                    return body
                return dec(body) if dcs & 0x0C == 8 else unpack7(body)
    raise RuntimeError("Operatordan cavab gəlmədi")
