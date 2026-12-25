"""SMS oxu/göndər (mətn rejimi, UCS2) və USSD sorğuları."""
from __future__ import annotations
import re
import time
from . import debuglog
from .engine import ATModem, FINAL, URC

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
        if line.startswith(URC[:5]) or line.strip() == "RING":
            continue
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
        debuglog.tx("AT+CMGS=")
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


CUSD = re.compile(r'\+CUSD:\s*\d+(?:,"([^"]*)"(?:,(\d+))?)?')
CUSD_LINE = re.compile(r"\+CUSD:[^\n]*\n")
PLAIN = str.maketrans("əıİğöüşçƏIĞÖÜŞÇ", "eiigouscEIGOUSC")
# "Sorğunuz qeydə alındı" tipli cavab: əsl nəticə sonra, ikinci cavabla və ya SMS ilə gəlir
ACK = re.compile(r"qeyde al|qebul|sorgu|gozle|sms (ile|vasite)|request|accepted|please wait|запрос|заявк|ожида")
AMOUNT = re.compile(r"\d\s*(azn|man|₼|qepik|qep)")


def _cusd_text(match) -> str:
    body, dcs = match[1] or "", int(match[2] or 15)
    if not HEX.fullmatch(body):
        return body
    # UCS2 rejimində 7-bit mətn də 00xx şəklində gələ bilər
    return dec(body) if dcs & 0x0C == 8 or (len(body) % 4 == 0 and body.startswith("00")) else unpack7(body)


def is_ack(text: str) -> bool:
    t = text.translate(PLAIN).lower()
    return bool(ACK.search(t)) and not AMOUNT.search(t)


def storage(m: ATModem) -> tuple[int, int] | None:
    """Gələn SMS-lərin yaddaşı: (dolu, ümumi). Dolu olanda yeni SMS qəbul olunmur."""
    n = re.findall(r'"\w+",(\d+),(\d+)', m.value("AT+CPMS?"))
    return (int(n[-1][0]), int(n[-1][1])) if n else None


def _storage_full(m: ATModem) -> bool:
    s = storage(m)
    return bool(s and s[1] and s[0] >= s[1])


def _follow_up(m: ATModem, before: list[dict], wait: float, step: float) -> list[str]:
    """İkinci USSD cavabını və ya yeni SMS-i gözlə."""
    key = lambda s: (s["index"], s["sender"], s["time"], s["text"])
    old, found, sms = {key(s) for s in before}, [], []
    end = time.monotonic() + wait
    while time.monotonic() < end:
        had = bool(sms)
        raw = m.read_until(CUSD_LINE, step)
        try:
            now = read_sms(m)
        except RuntimeError:             # SIM bir anlıq məşğul ola bilər
            now = []
        lines, m.cusd = [raw, *m.cusd], []
        for x in CUSD.finditer("\n".join(lines)):
            if t := _cusd_text(x):
                found.append(t)
        sms = [s for s in now if key(s) not in old] or sms
        # SMS bir neçə hissəli ola bilər: birincidən sonra bir dəfə də yoxla
        if had or any(not is_ack(t) for t in found):
            break
    return found + [f"SMS · {s['sender']}:\n{s['text']}" for s in sms]


USSD_ERR = {"4": "Operator bu kodu dəstəkləmir", "5": "Operator cavab vermədi (vaxt bitdi)"}


def split_text(text: str, size: int = 70) -> list[str]:
    """Uzun mətni 70 simvolluq SMS-lərə bölür (mümkünsə, sözü kəsmədən)."""
    out = []
    while len(enc(text)) > size * 4:
        n = size
        while len(enc(text[:n])) > size * 4:
            n -= 1
        cut = text.rfind(" ", n // 2, n + 1)
        n = cut if cut > 0 else n
        out.append(text[:n].rstrip())
        text = text[n:].lstrip()
    return [x for x in out + [text] if x]


def ussd(m: ATModem, code: str, wait: float = 40, step: float = 3, first_wait: float = 20) -> str:
    if not re.fullmatch(r"[*#0-9]+", code):
        raise ValueError("USSD kodu yalnız * # və rəqəmlərdən ibarət olmalıdır")
    done = re.compile(r"\+CUSD:[^\n]*\n|ERROR")
    error = "Operatordan cavab gəlmədi"
    with m.lock:
        m.ussd_more = False
        try:
            before = read_sms(m)         # sonra gələn SMS-i köhnələrdən ayırmaq üçün
        except RuntimeError:
            before = None
        m.send('AT+CSCS="GSM"')
        # Bir çox Huawei modem kodu 7-bit qablaşdırılmış hex kimi gözləyir.
        for form in (pack7(code), code):
            m.ser.reset_input_buffer()
            m.cusd = []
            debuglog.tx("AT+CUSD=")
            m.ser.write(f'AT+CUSD=1,"{form}",15\r'.encode())
            raw = m.read_until(done, first_wait)
            r = CUSD.search(raw)
            status = re.search(r"\+CUSD:\s*(\d)", raw)
            if status and status[1] in USSD_ERR:
                error = USSD_ERR[status[1]]
                continue
            if not r and "ERROR" in raw:
                continue                 # bu forma qəbul olunmadı, sorğu getməyib
            first = _cusd_text(r) if r and r[1] else ""
            m.ussd_more = bool(status and status[1] == "1")
            if first and (before is None or m.ussd_more or not is_ack(first)):
                return first
            # Cavab ikinci USSD və ya SMS ilə gəlir. Kod təkrar göndərilmir (ödənişli ola bilər)
            more = _follow_up(m, before, wait, step) if before is not None else []
            if not more:
                more = ["SMS yaddaşı doludur, ona görə cavab gələ bilmir. Köhnə mesajları silib "
                        "yenidən yoxlayın." if _storage_full(m) else
                        "Cavab hələ gəlməyib. Gələn kimi Mesajlar bölməsində özü görünəcək."]
            return "\n\n".join([x for x in [first, *more] if x])
    raise RuntimeError(error)


def ussd_cancel(m: ATModem) -> None:
    m.ussd_more = False
    m.send("AT+CUSD=2", 5)
