"""Telegram bot. Panelin içində işləyir və onun modemini paylaşır (COM portu
iki proqram eyni anda aça bilməz). Yalnız icazə verilmiş chat id-lərə cavab verir."""
from __future__ import annotations
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from .device import Manager

HELP = ("Modem botu:\n"
        "/status — cihaz və siqnal\n"
        "/sms — gələn SMS-lər\n"
        "/send NÖMRƏ MƏTN — SMS göndər\n"
        "/ussd KOD — USSD (məs. /ussd *100#)\n"
        "/balans — operatorun balans kodu (Azercell-də 0,10 AZN)\n"
        "/at ƏMR — AT əmri (təhlükəsiz)")


class Bot:
    def __init__(self, token: str, allowed: set[str], mgr: Manager):
        if not re.fullmatch(r"\d+:[\w-]{20,}", token):
            raise ValueError("Bot token düzgün deyil")
        if not allowed or not all(re.fullmatch(r"\d+", x) for x in allowed):
            raise ValueError("Öz chat id-nizi yazın (yalnız rəqəm). Boş olsa bot işə düşmür.")
        self.api = f"https://api.telegram.org/bot{token}"
        self.allowed = allowed
        self.mgr = mgr
        self.stop = threading.Event()
        self.state = "qoşulur"
        self.offset = 0

    def _call(self, method: str, **params) -> dict:
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(f"{self.api}/{method}", data=data, timeout=70) as r:
            return json.load(r)

    def send(self, chat: str, text: str) -> None:
        for i in range(0, len(text), 3500):      # Telegram limiti
            self._call("sendMessage", chat_id=chat, text=text[i:i + 3500] or "-")

    def _ensure(self):
        if not self.mgr.modem:
            self.mgr.connect("auto")

    def handle(self, chat: str, text: str) -> str:
        cmd, _, arg = text.strip().partition(" ")
        cmd, arg = cmd.lower(), arg.strip()
        if cmd in ("/start", "/help"):
            return HELP
        self._ensure()
        if cmd == "/status":
            s = self.mgr.run(lambda m: m.snapshot())
            return (f"{s['model']} · {s['mode']}\nIMEI: {s['imei']}\nFirmware: {s['firmware']}\n"
                    f"SIM: {s['sim']}\n" + (f"→ {s['sim_hint']}\n" if s.get("sim_hint") else "") +
                    f"Operator: {s['operator']}\nSiqnal: {s['signal']}\nKilid: {s['lock']}")
        if cmd == "/sms":
            lst = self.mgr.run(lambda m: m.read_sms())
            if not lst:
                return "SMS yoxdur"
            return "\n\n".join(f"{s['sender']} ({s['time']}):\n{s['text']}" for s in lst[:20])
        if cmd == "/send":
            num, _, body = arg.partition(" ")
            if not body:
                return "İstifadə: /send +994501234567 mətn"
            self.mgr.run(lambda m: m.send_sms(num, body))
            return "Göndərildi"
        if cmd in ("/ussd", "/balans"):
            if cmd == "/ussd":
                return self.mgr.run(lambda m: m.ussd(arg))
            return self.mgr.run(lambda m: m.ussd(m.snapshot()["balance"]["code"]))
        if cmd == "/at":
            return self.mgr.run(lambda m: m.at(arg))
        return "Naməlum əmr. /help"

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                upd = self._call("getUpdates", offset=self.offset, timeout=25)
                self.state = "işləyir"
            except urllib.error.HTTPError as e:      # xəta mətnində token olan ünvan göstərilmir
                self.state = {401: "token yanlışdır", 404: "token yanlışdır",
                              409: "bu bot başqa yerdə də işləyir"}.get(e.code, f"Telegram xətası {e.code}")
                self.stop.wait(10)
                continue
            except (OSError, ValueError):
                self.state = "internet yoxdur, təkrar yoxlanır"
                self.stop.wait(5)
                continue
            for u in upd.get("result", []):
                self.offset = u["update_id"] + 1
                msg = u.get("message") or {}
                chat, text = str(msg.get("chat", {}).get("id", "")), msg.get("text", "")
                # Bot bağlı olanda yazılmış köhnə əmrlər icra olunmur
                if not text or chat not in self.allowed or time.time() - msg.get("date", 0) > 120:
                    continue
                try:
                    answer = self.handle(chat, text)
                except Exception as e:
                    answer = f"Xəta: {e}"
                try:
                    self.send(chat, answer)
                except (OSError, ValueError):
                    self.state = "cavab göndərilmədi"


CONFIG = Path(os.environ.get("APPDATA") or Path.home()) / "HuaweiModem" / "bot.json"


class Service:
    """Botu işə salır/dayandırır; token yalnız bu kompüterdə saxlanır."""
    def __init__(self, mgr: Manager):
        self.mgr, self.bot = mgr, None

    def start(self, token: str, allowed: str, save: bool = True) -> dict:
        ids = {x for x in re.split(r"[\s,;]+", allowed) if x}
        bot = Bot(token.strip(), ids, self.mgr)
        self._halt()
        if save:
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps({"token": token.strip(), "allowed": ",".join(sorted(ids))}), "utf-8")
            os.chmod(CONFIG, 0o600)
        self.bot = bot
        threading.Thread(target=bot.run, daemon=True).start()
        return self.status()

    def _halt(self):
        if self.bot:
            self.bot.stop.set()
        self.bot = None

    def remove(self) -> dict:
        self._halt()
        CONFIG.unlink(missing_ok=True)
        return self.status()

    def load(self) -> None:
        try:
            c = json.loads(CONFIG.read_text("utf-8"))
            self.start(c["token"], c["allowed"], save=False)
        except (OSError, ValueError, KeyError):
            pass

    def status(self) -> dict:
        return {"on": bool(self.bot), "state": self.bot.state if self.bot else "sönülü"}
