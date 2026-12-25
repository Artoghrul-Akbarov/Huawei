"""SIM menyusu (STK): ^STSF açır, ^STIN xəbər verir, ^STGI məzmunu verir, ^STGR cavab göndərir.

Format Huawei MG323 AT sənədindən götürülüb; firmware-dən asılı olaraq fərqlənə bilər.
PIN sorğuları yalnız göstərilir: cavabın formatı real modemdə yoxlanmayıb,
səhv format PIN cəhdini xərcləyə bilər.
"""
from __future__ import annotations
import csv
import re
import time
from .connection import _at

STIN = re.compile(r"\^STIN:\s*(\d+)(?:,\s*(\d+))?")
KINDS = {0: "menu", 1: "text", 2: "input", 3: "input", 4: "call", 6: "menu"}
SECRET = re.compile(r"\bPIN|PİN|parol|şifrə|sifre|пароль|пин", re.I)


NOTHING = "SIM-dən davamı gəlmədi"


def alpha(h: str) -> str:
    """SIM mətni: 80/81/82 ilə başlayan UCS2, qalanı GSM."""
    try:
        b = bytes.fromhex(h)
    except ValueError:
        return h
    if not b:
        return ""
    if b[0] == 0x80:
        body = b[1:]
        return body[:len(body) // 2 * 2].decode("utf-16-be", "replace").rstrip("\uffff")
    if b[0] in (0x81, 0x82) and len(b) > 3:
        base, body = (b[2] << 7, b[3:]) if b[0] == 0x81 else (b[2] << 8 | b[3], b[4:])
        return "".join(chr(base + (c & 0x7F)) if c & 0x80 else chr(c) for c in body[:b[1]])
    return b.rstrip(b"\xff").decode("latin-1")


def coded(h: str, code: str) -> str:
    try:
        b = bytes.fromhex(h)
    except ValueError:
        return h
    return b.decode("utf-16-be", "replace") if code == "8" else alpha(h)


def _get(m, kind: int, idx: int) -> dict | None:
    raw = m.send(f"AT^STGI={kind},{idx}", 10)
    if not raw.endswith("OK"):
        return None
    rows = [next(csv.reader([x], skipinitialspace=True)) for x in re.findall(r"\^STGI:\s*([^\n]+)", raw)]
    if not rows:
        return None
    g = lambda i: rows[0][i].strip() if len(rows[0]) > i else ""
    s = {"cmd": kind, "idx": idx, "kind": KINDS.get(kind, "text"), "title": "", "items": [], "secret": False}
    if kind in (0, 6):
        s["title"] = alpha(g(2))
        s["items"] = [{"id": int(r[0]), "text": alpha(r[2])} for r in rows[1:] if len(r) > 2 and r[0].isdigit()]
        return s if s["items"] else None
    s["title"] = coded(g(0), g(1))
    if kind == 2:
        s |= {"format": g(2), "min": 1, "max": 1}
    if kind == 3:
        s |= {"format": g(2), "min": int(g(5) or 1), "max": int(g(6) or 255)}
    s["secret"] = kind in (2, 3) and (bool(SECRET.search(s["title"])) or (kind == 3 and g(4) == "0"))
    return s


def _wait(m, timeout: float) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not m.stin:
            m.capture(m.read_until(re.compile(r"\^STIN:[^\n]*\n"), min(1, timeout)))
        while m.stin:
            r = STIN.search(m.stin.pop(0))
            kind, idx = int(r[1]), int(r[2] or 0)
            if kind == 99:
                return {"kind": "end", "title": "SIM əməliyyatı bitdi"}
            if kind in KINDS and (s := _get(m, kind, idx)):
                m.stk = s
                return s
    return {"kind": "end", "title": NOTHING}


def waiting(lines: list[str]) -> list[tuple[int, int]]:
    """Cavab gözləyən mətn/giriş sorğuları (son ^STIN: 99-dan sonrakılar)."""
    out: list[tuple[int, int]] = []
    for ln in lines:
        if r := STIN.search(ln):
            kind = int(r[1])
            if kind == 99:
                out = []
            elif kind in (1, 2, 3):
                out.append((kind, int(r[2] or 0)))
    return out


def _request(m) -> dict | None:
    for kind, idx in reversed(waiting(m.stin)):
        if s := _get(m, kind, idx):
            m.stk = s
            m.stin.clear()
            return s
    return None


def open_menu(modem) -> dict:
    m = _at(modem)
    m.send("AT^CURC=1")                  # ^STIN bildirişləri gəlsin
    r = re.search(r"\^STSF:\s*(\d)", m.value("AT^STSF?"))
    if not r:
        raise RuntimeError("Modem SIM menyusunu dəstəkləmir")
    if r[1] == "0" and not (m.ok("AT^STSF=1,0") or m.ok("AT^STSF=1")):
        raise RuntimeError("SIM menyusu açılmadı")
    s = None
    if m.stin:                               # gözləyən proaktiv sorğu (məs. Asan İmza PIN) varsa, onu göstər
        p = _wait(m, 2)
        if p.get("cmd") in KINDS:
            s = p
    if s is None:
        s = _get(m, 0, 0)
        if not s and r[1] == "0":
            s = _wait(m, 8)
            s = s if s.get("cmd") == 0 else None
    if not s:
        raise RuntimeError("SIM menyusu hələ oxunmur. Modemi çıxarıb yenidən taxın və təkrar açın. "
                           "Yenə alınmasa, bu SIM-də menyu yoxdur.")
    m.stk, m.stk_on = s, True
    if s.get("kind") == "menu":              # menyu oxunan kimi sorğu gələ bilər: menyu əvəzinə onu göstər
        m.capture(m.read_until(re.compile(r"\^STIN:\s*[123][^\n]*\n"), 1))
        s = _request(m) or s
    return s


def pending(modem) -> dict:
    """SIM özü sorğu göndərib (məs. operator və ya imza sorğusu)."""
    m = _at(modem)
    menu = m.stk if m.stk and m.stk.get("kind") == "menu" else None
    p = _wait(m, 3)
    if menu and p.get("title") == NOTHING:
        m.stk = menu
        return menu
    return p


def _meaty(raw: str) -> bool:
    """STGI cavabında həqiqi məzmun (mətn/parametr) varmı — boş `^STGI:,,,` və ya ERROR deyil."""
    s = raw.strip()
    if "ERROR" in s:
        return False
    b = re.sub(r"\^STGI:\s*", "", s).replace("OK", "").strip(" ,\n")
    return bool(re.search(r"[0-9A-Za-z]", b))


def diag(modem) -> dict:
    """Diaqnostika (passiv, təhlükəsiz): əvvəl STK vəziyyətini SIFIRLA (^STSF=0→1) ki,
    ilişib qalmış cavabsız proaktiv sorğu təmizlənsin. Sonra ~50 saniyə PASSİV dinlə:
    SIM-ə HEÇ NƏ göndərmir (STGR yox, PIN yox). Yalnız mətn(1)/giriş(3) sorğusu gələrsə
    onun məzmununu OXUYUR (yalnız oxu). Menyu/seçim (tip 5 və s.) sadəcə qeyd olunur,
    toxunulmur — SIM-in öz-özünə əsl giriş sorğusunu göndərib-göndərmədiyini görmək üçün.
    Düyməni basan kimi Asan İmza girişini başlat."""
    m = _at(modem)
    stsf = m.value("AT^STSF?")
    m.send("AT^STSF=0")                       # ilişib qalmış proaktiv sorğunu təmizlə
    m.stin.clear()
    m.ok("AT^STSF=1,0") or m.ok("AT^STSF=1") or m.ok("AT^STSF=1,1")
    m.send("AT^CURC=1")
    seen, probe, done = [], [], set()
    end = time.monotonic() + 48
    while time.monotonic() < end:
        m.capture(m.read_until(re.compile(r"\^STIN:[^\n]*\n"), 2))
        if not m.stin:
            m.send("AT")                      # portu boşalt (yalnız oxumaq üçün)
            continue
        while m.stin:
            rr = STIN.search(m.stin.pop(0))
            if not rr:
                continue
            t, idx = int(rr[1]), int(rr[2] or 0)
            seen.append(f"{t},{idx}")
            probe.append(f"— ^STIN:{t},{idx} —")
            # hər proaktiv sorğuda bütün STGI tiplərini OXU (yalnız oxu, STGR yox, PIN yox)
            for ct, ci in [(t, idx), (0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0)]:
                if (t, idx, ct, ci) in done:
                    continue
                done.add((t, idx, ct, ci))
                raw = m.send(f"AT^STGI={ct},{ci}", 6).strip()
                if ct == t or _meaty(raw):
                    probe.append(f"> AT^STGI={ct},{ci}\n{raw}")
    return {"stsf": stsf.strip() or "-", "curc": m.value("AT^CURC?").strip() or "-",
            "seen": seen, "probe": probe, "stgr": list(getattr(m, "_stgr_log", [])),
            "stin": list(m.stin), "log": list(m.stk_log)}


def answer(modem, cmd: int, idx: int, action: str, data="") -> dict:
    m = _at(modem)
    s = m.stk
    if not s or (s["cmd"], s["idx"]) != (cmd, idx):
        raise RuntimeError("Bu SIM sorğusu artıq keçib. Menyunu yenidən açın.")
    if action == "cancel":
        if cmd == 0:
            return s
        tail = "0"
    elif s["kind"] == "menu":
        if data not in [i["id"] for i in s["items"]]:
            raise ValueError("Menyu bəndi düzgün deyil")
        tail = f"1,{data}"
    elif s["kind"] == "text":
        tail = "1"
    elif s["kind"] == "input":
        data = str(data)
        if not s["min"] <= len(data) <= s["max"]:
            raise ValueError(f"{s['min']}-{s['max']} simvol yazın")
        if not re.fullmatch(r"[0-9*#+]+" if s["format"] == "2" else r'[\x20-\x21\x23-\x7e]+', data):
            raise ValueError("Yalnız rəqəm yazın" if s["format"] == "2" else "Yalnız latın hərfləri və rəqəm yazın")
        tail = f'1,"{data}"'
    else:
        raise RuntimeError("SIM zəng etmək istəyir. Bu, proqramdan dəstəklənmir, ləğv edin.")
    if s["kind"] == "menu" and action != "cancel":
        m.send("AT")                                        # gəlmiş bildirişləri oxu
        if p := _request(m):                                # gözləyən sorğunu seçimlə SİLMƏ, onu göstər
            return p
    m.stin.clear()
    raw = m.send(f"AT^STGR={cmd},{idx},{tail}", 15)          # BİR DƏFƏ göndərilir, təkrar yoxdur
    m._stgr_log = (getattr(m, "_stgr_log", []) + [f"> AT^STGR={cmd},{idx}\n{raw.strip()}"])[-10:]
    busy = "CME ERROR: 14" in raw          # Asan İmza girişində gözləniləndir: sorğu bir saniyə sonra ^STIN ilə gəlir
    m.stk = None
    if not raw.endswith("OK") and not busy:
        raise RuntimeError("SIM cavabı qəbul etmədi: " + (raw.strip().replace("\n", " ")[-140:] or "ERROR"))
    nxt = _wait(m, 25)
    if busy and nxt.get("title") == NOTHING:
        raise RuntimeError("SIM məşğuldur, davamı gəlmədi")
    return nxt


def surface(modem) -> dict:
    """Giriş siqnalı (^STIN: 5) gələndə istifadəçinin razılığı ilə TƏK seçimi proqram edir.

    Hər giriş üçün bir dəfə: yalnız Asan İmza menyusunda kilid açma bəndi, bir STGR, təkrar yoxdur.
    Davam və PIN istifadəçinindir. Başqa hər halda heç nə göndərilmir."""
    m = _at(modem)
    now = time.monotonic()
    nothing = {"kind": "end", "title": ""}
    if m.auto_seq == m.login_seq or now - m.login_at > 30 or now - m.auto_at < 10:
        return nothing
    m.auto_seq = m.login_seq                      # alınmasa da ikinci cəhd yoxdur
    s = open_menu(modem)
    if s.get("kind") != "menu":
        return s                                  # sorğu onsuz da gəlib
    item = next((i for i in s["items"] if re.search("kilid", i["text"], re.I)), None)
    if s.get("cmd") != 0 or not item or not re.search(r"asan\s*[iİ]mza", s["title"], re.I):
        return nothing
    time.sleep(1.5)                               # jurnalda uğurlu əl seçimi qədər fasilə
    m.auto_at = time.monotonic()
    return answer(modem, s["cmd"], s["idx"], "ok", item["id"])


def close_menu(modem) -> str:
    m = _at(modem)
    m.stk, m.stk_on = None, False
    m.stin.clear()
    return "SIM menyusu bağlandı"           # STK və bildirişlər açıq qalır, yoxsa giriş sorğusu gəlməz
