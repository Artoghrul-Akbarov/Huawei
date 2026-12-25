"""Modemi tapır və COM / HiLink modemləri eyni interfeysə gətirir.

Panel və Telegram bot bu modulun `Manager`-indən istifadə edir — hər ikisi
eyni modemi idarə edir, kod təkrarlanmır.
"""
from __future__ import annotations
import re
import threading
import time
import serial
import serial.tools.list_ports
from . import guard, info, messaging
from .engine import ATModem
from . import drivers
from .hilink import HiLink, HOST

HUAWEI_VID = 0x12D1
MAX_COMMANDS = 10
NEXT_AT = re.compile(r"\s+(?=AT(?:[+^&]|[IZ]\b|E\d|\s|$))", re.I)


def split_commands(text: str) -> list[str]:
    """Hər sətirdə və ya boşluqla yazılmış AT əmrlərini ayırır; dırnaq içinə toxunmur."""
    out = []
    for line in (text or "").splitlines():
        start = 0
        for x in NEXT_AT.finditer(line):
            if line.count('"', 0, x.start()) % 2 == 0:
                out.append(line[start:x.start()])
                start = x.end()
        out.append(line[start:])
    return [c.strip() for c in out if c.strip()]


def ports() -> list[dict]:
    """COM portlar; əmr portu ola biləcək Huawei portları əvvəldə."""
    out = []
    for p in serial.tools.list_ports.comports():
        name = p.description or p.device
        huawei = p.vid == HUAWEI_VID or "huawei" in name.lower() or name.startswith("FC - ")
        rank = 0 if huawei and "PC UI" in name else 1 if huawei else 2
        out.append({"id": p.device, "name": name, "huawei": huawei, "rank": rank})
    return sorted(out, key=lambda x: x["rank"])


class SerialModem:
    """COM portlu (stick/21.x) modem."""
    kind = "COM"

    def __init__(self, port: str):
        self.port = port
        try:
            self.m = ATModem(port)
        except (OSError, ValueError) as e:
            text = str(e).lower()
            if any(w in text for w in ("denied", "permission", "access", "engellendi")):
                raise RuntimeError(f"{port} məşğuldur. Mobile Partner və ya başqa modem proqramını bağlayın.") from e
            raise RuntimeError(f"{port} açılmadı. Modemi çıxarıb yenidən taxın.") from e
        try:
            if not (self.m.ok("AT") or self.m.ok("AT")):
                raise RuntimeError(f"{port} cavab vermir. 'PC UI' adlı portu seçin.")
            self.m.send("ATE0")
            self.m.send("AT+COPS=3,0")    # operator adı mətnlə gəlsin
            self._route_reports()
            self._enable_stk()            # Asan İmza kimi proaktiv SIM sorğuları porta gəlsin
        except Exception:
            self.m.close()
            raise

    def _route_reports(self) -> None:
        """Modemin öz bildirişləri (^STIN və s.) yalnız bir porta gedir: ^PORTSEL 0 = PC UI, 1 = modem portu.
        İstifadə etdiyimiz porta yönəlt. Windows-un öz drayveri ilə yalnız modem portu açılır."""
        try:
            name = next((p["name"] for p in ports() if p["id"] == self.port and p["huawei"]), None)
            now = re.search(r"\^PORTSEL:\s*([01])", self.m.value("AT^PORTSEL?"))
            want = name and ("0" if "PC UI" in name else "1")
            if want and now and now[1] != want:
                self.m.ok(f"AT^PORTSEL={want}")
        except Exception:
            pass

    def _enable_stk(self) -> None:
        """SIM Toolkit-i aç ki, SIM-in öz-özünə göndərdiyi sorğular (məs. Asan İmza)
        menyu açmadan ^STIN bildirişi kimi porta gəlsin. Alınmasa, sükutla keç."""
        try:
            r = self.m.value("AT^STSF?")
            if re.search(r"\^STSF:\s*0", r) and not self.m.ok("AT^STSF=1,0"):
                self.m.ok("AT^STSF=1")
            self.m.send("AT^CURC=1")      # ^STIN kimi bildirişlər aktiv olsun
        except Exception:
            pass

    def snapshot(self) -> dict:
        d = info.identify(self.m)
        return {"mode": f"COM · {self.port}", "kind": self.kind, "model": d["model"] or "-",
                "imei": d["imei"] or "-", "firmware": d["firmware"] or "-",
                "hardware": info.hardware(self.m) or "-", **self.status()}

    def status(self) -> dict:
        s = info.signal(self.m)
        lk = info.lock_status(self.m)
        sim = info.sim_info(self.m)
        op = info.operator(self.m)
        return {"sim": sim["text"], "sim_hint": sim["hint"], "network": info.network_registration(self.m),
                "operator": op or "-", "balance": info.balance(op), "tech": info.net_tech(self.m),
                "signal": f"{s['dbm']} dBm ({s['quality']})" if s["dbm"] is not None else s["quality"],
                "signal_level": info.level(s["dbm"]), "lock": lk["text"],
                "locked": lk.get("status") in ("1", "3") if lk["supported"] else None,
                "attempts": lk.get("attempts_left")}

    def read_sms(self): return messaging.read_sms(self.m)
    def delete_index(self, i): return messaging.delete_one(self.m, i)
    def delete_sms(self, items): return messaging.delete_listed(self, items)
    def send_sms(self, n, t): messaging.send_sms(self.m, n, t)
    def ussd(self, c): return messaging.ussd(self.m, c)

    def at(self, cmd: str) -> str:
        """Bir və ya bir neçə əmr. Hamısı əvvəlcə yoxlanır: biri bağlıdırsa, heç biri getmir."""
        cmds = split_commands(cmd)
        if not cmds:
            raise ValueError("AT əmri yazın")
        if len(cmds) > MAX_COMMANDS:
            raise ValueError(f"Bir dəfəyə ən çox {MAX_COMMANDS} əmr göndərmək olar")
        for c in cmds:
            if not re.fullmatch(r"[Aa][Tt][\x20-\x7e]{0,200}", c):
                raise ValueError(f"Əmr AT ilə başlamalıdır: {c[:40]}")
            if not guard.allowed(c):
                raise ValueError(f"Bu əmr bağlıdır: {c[:40]}\nKonsol yalnız təhlükəsiz bilinən əmrləri "
                                 "buraxır. Heç nə göndərilmədi.")
        answers = [self.m.send(c, 15) or "(cavab yoxdur)" for c in cmds]
        if len(cmds) == 1:
            return answers[0]
        return "\n\n".join(f"> {c}\n{re.sub(chr(10) + '{2,}', chr(10), a)}" for c, a in zip(cmds, answers))

    def unlock(self, code: str) -> dict:
        """Operatordan alınmış kodu BİR dəfə yoxlayır. Kod hesablamır, təkrar cəhd etmir."""
        if not re.fullmatch(r"\d{8,16}", code or ""):
            raise ValueError("Kod 8-16 rəqəm olmalıdır")
        before = info.lock_status(self.m)
        if not before["supported"]:
            raise RuntimeError("Kilid vəziyyəti oxunmur, kod göndərilmədi. SIM-in taxılı olduğunu yoxlayın.")
        if before["status"] == "2":
            raise RuntimeError("Modem artıq açıqdır, kod lazım deyil")
        if before["attempts_left"] < 1:
            raise RuntimeError("Kod cəhdləri bitib, kod göndərilmədi")
        accepted = self.m.send(f'AT^CARDLOCK="{code}"', 20).endswith("OK")
        after = info.lock_status(self.m)
        return {"ok": accepted and after.get("status") == "2", "text": after["text"]}

    def close(self): self.m.close()


class HiLinkModem(HiLink):
    """HiLink (22.x) modem. COM rejiminə keçirə bilir."""
    kind = "HiLink"

    def snapshot(self) -> dict:
        s = super().snapshot()
        return {**s, "kind": self.kind, "network": "-", "signal": s["signal_rssi"],
                "balance": info.balance(s["operator"]),
                "locked": None, "attempts": None}

    status = snapshot

    def delete_sms(self, items): return messaging.delete_listed(self, items)

    def at(self, cmd):
        raise RuntimeError("AT konsol yalnız COM rejimində işləyir.")

    def unlock(self, code):
        raise RuntimeError("Kod daxil etmək üçün əvvəl modemi COM rejiminə keçirin.")

    def to_com(self, wait: float = 30) -> str:
        old = {p["id"] for p in ports() if p["huawei"]}
        tries = [("/CGI", '<api version="1.0"><header><function>switchMode</function></header>'
                          "<body><request><switchType>1</switchType></request></body></api>"),
                 ("/api/device/mode", "<request><mode>1</mode></request>")]
        for path, body in tries:
            try:
                self._session()
                self._raw(path, '<?xml version="1.0" encoding="UTF-8"?>' + body)
            except RuntimeError:
                pass    # bəzi modemlər cavabsız yenidən qoşulur; nəticəni port göstərir
            end = time.monotonic() + wait
            while time.monotonic() < end:
                new = [p for p in ports() if p["huawei"] and p["id"] not in old]
                if new:
                    return new[0]["id"]
                time.sleep(1)
        raise RuntimeError("COM port görünmədi. Huawei driver çatmır və ya Windows onu bloklayır.")


def _open_serial(port: str):
    m = SerialModem(port)
    try:
        return m, m.snapshot()
    except Exception:
        m.close()          # açıq qalsa, növbəti cəhddə port "məşğul" görünər
        raise


def open_modem(target: str = "auto", host: str = HOST):
    if target == "hilink":
        m = HiLinkModem(host)
        return m, m.snapshot()
    if target not in ("auto", "", None):
        if target not in {p["id"] for p in ports()}:
            raise RuntimeError(f"{target} artıq yoxdur. Başqa port seçin.")
        return _open_serial(target)
    errors = []
    for p in ports():
        if not p["huawei"]:
            continue
        try:
            return _open_serial(p["id"])
        except RuntimeError as e:
            errors.append(str(e))
        except OSError:
            errors.append(f"{p['id']} hələ hazır deyil")
    try:
        m = HiLinkModem(host, timeout=3)
        return m, m.snapshot()
    except RuntimeError:
        if not any(p["huawei"] for p in ports()) and (note := drivers.problem()):
            raise RuntimeError(note) from None
        raise RuntimeError(errors[0] if errors else
                           "Modem tapılmadı. Modemi taxın, 20-30 saniyə gözləyib yenidən yoxlayın.") from None


class Manager:
    """Bir aktiv modem. Panel və bot bunu paylaşır. Eyni anda bir əməliyyat."""
    def __init__(self):
        self.modem = None
        self.lock = threading.Lock()
        self.seq, self.snap, self.note = 0, None, ""    # panel dəyişikliyi seq ilə bilir
        self._missing = self._tick = 0
        self._watching = False

    def _set(self, opened) -> dict:
        self.modem, self.snap = opened
        self.seq, self.note, self._missing = self.seq + 1, "", 0
        return self.snap

    def link(self) -> dict:
        return {"connected": bool(self.modem), "seq": self.seq, "snapshot": self.snap, "note": self.note,
                **({"driver": drivers.NOTES[self.note]} if not self.modem and self.note in drivers.NOTES else {})}

    def tick(self) -> None:
        """Modem yoxdursa tapıb qoşulur, çıxarılıbsa bağlantını buraxır."""
        if self.lock.locked():
            return                      # istifadəçinin əməliyyatı gedir
        all_ports = ports()
        found = [p["id"] for p in all_ports if p["huawei"]]
        m = self.modem
        if isinstance(m, SerialModem):
            self._missing = 0 if any(p["id"] == m.port for p in all_ports) else self._missing + 1
            if self._missing >= 2:
                self.run(lambda cur: self._drop() if cur is m else None, need=False)
            return
        if m:
            return
        self._tick += 1
        if not found and self._tick % 5 != 1:      # HiLink ünvanı nadir yoxlanır
            if self.note not in drivers.NOTES:
                self.note = ""
            return

        def work(cur):
            if not cur:
                self._set(open_modem("auto"))
        try:
            self.run(work, need=False)
        except RuntimeError as e:
            self.note = str(e) if found or str(e) in drivers.NOTES else ""

    def watch(self, every: float = 3) -> None:
        if self._watching:
            return
        self._watching = True

        def loop():
            while True:
                try:
                    self.tick()
                except Exception as e:      # axtarış heç vaxt dayanmamalıdır
                    self.note = str(e)
                time.sleep(every)
        threading.Thread(target=loop, daemon=True).start()

    def _drop(self):
        if self.modem:
            self.seq, self.snap = self.seq + 1, None
            try:
                self.modem.close()
            except Exception:
                pass
        self.modem = None

    def run(self, fn, need=True):
        if not self.lock.acquire(timeout=20):
            raise RuntimeError("Modem məşğuldur, əvvəlki əməliyyat bitsin")
        try:
            if need and not self.modem:
                raise RuntimeError("Əvvəlcə modemə qoşulun")
            return fn(self.modem)
        except (OSError, TypeError) as e:   # pyserial: modem çıxarıldı
            self._drop()
            raise RuntimeError("Modemlə əlaqə kəsildi. Modemi yoxlayıb yenidən qoşulun.") from e
        finally:
            self.lock.release()

    def connect(self, target="auto", host=HOST):
        def work(_):
            self._drop()
            return self._set(open_modem(target, host))
        return self.run(work, need=False)

    def to_com(self):
        def work(m):
            if not isinstance(m, HiLinkModem):
                raise RuntimeError("Modem onsuz da COM rejimindədir")
            m.to_com()
            self._drop()
            time.sleep(2)
            return self._set(open_modem("auto"))
        return self.run(work)
