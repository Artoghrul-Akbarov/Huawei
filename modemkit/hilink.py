"""HiLink rejimli Huawei modemlər: COM portu əvəzinə modemin öz HTTP/XML API-si."""
from __future__ import annotations
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from xml.sax.saxutils import escape

HOST = "192.168.8.1"
ERRORS = {
    "100002": "modem bu funksiyanı dəstəkləmir",
    "100003": "giriş tələb olunur (modemin veb səhifəsində parol qoyulub)",
    "100004": "modem məşğuldur, bir az sonra yenidən yoxlayın",
    "111019": "USSD cavabı hələ gəlməyib",
    "111020": "operatordan USSD cavabı gəlmədi",
    "113018": "SMS yaddaşı məşğuldur",
}
TOKEN_ERRORS = {"125001", "125002", "125003"}


class HiLinkError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(f"Modem xətası {code}: {ERRORS.get(code, 'naməlum xəta')}")


class HiLink:
    def __init__(self, host: str = HOST, timeout: float = 8):
        self.base = f"http://{host}"
        self.timeout = timeout
        # Modem lokaldır: sistem proksisindən keçməməlidir
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.headers: dict[str, str] = {}
        self._session()

    def _raw(self, path: str, body: str | None = None) -> ET.Element:
        h = dict(self.headers)
        if body is not None:
            h["Content-Type"] = "text/xml; charset=UTF-8"
        req = urllib.request.Request(self.base + path, headers=h,
                                     data=body.encode() if body is not None else None)
        try:
            with self.http.open(req, timeout=self.timeout) as r:
                data = r.read(1_000_000)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Modem HTTP {e.code} qaytardı ({path})") from e
        except OSError as e:
            raise RuntimeError(f"Modemə qoşulmaq olmadı: {self.base}") from e
        try:
            root = ET.fromstring(data)
        except ET.ParseError as e:
            raise RuntimeError(f"Modemdən gözlənilməz cavab gəldi ({path})") from e
        if root.tag == "error":
            raise HiLinkError(root.findtext("code") or "?")
        return root

    def _session(self) -> None:
        """Sessiya və token; köhnə firmware-lərdə yalnız token, ya da heç biri olmur."""
        self.headers = {}
        try:
            r = self._raw("/api/webserver/SesTokInfo")
            ses, tok = r.findtext("SesInfo") or "", r.findtext("TokInfo") or ""
            if ses:
                self.headers["Cookie"] = ses if "=" in ses else f"SessionID={ses}"
        except RuntimeError:
            try:
                tok = self._raw("/api/webserver/token").findtext("token") or ""
            except RuntimeError:
                tok = ""
        if tok:
            self.headers["__RequestVerificationToken"] = tok

    def get(self, path: str) -> ET.Element:
        try:
            return self._raw(path)
        except HiLinkError as e:
            if e.code not in TOKEN_ERRORS:
                raise
            self._session()
            return self._raw(path)

    def post(self, path: str, inner: str) -> ET.Element:
        self._session()   # token birdəfəlikdir
        return self._raw(path, f'<?xml version="1.0" encoding="UTF-8"?><request>{inner}</request>')

    def _try(self, path: str) -> dict[str, str]:
        try:
            return {e.tag: (e.text or "").strip() for e in self.get(path).iter()}
        except RuntimeError:
            return {}

    # --- panelin istifadə etdiyi funksiyalar ---
    def snapshot(self) -> dict:
        """Panel üçün bütün vəziyyət bir dict-də. Modem çatmırsa xəta qaldırır."""
        d = self._try("/api/device/information")
        st = self._try("/api/monitoring/status")
        if not d and not st:
            self.get("/api/monitoring/status")   # əsl xətanı üzə çıxar
        sig = self._try("/api/device/signal")
        op = self._try("/api/net/current-plmn")
        pin = self._try("/api/pin/status")
        lk = self._try("/api/pin/simlock")
        sim = {"255": "SIM yoxdur", "256": "SIM xətası", "257": "SIM hazırdır",
               "258": "SIM hazırdır", "259": "SIM hazırdır", "260": "PIN kodu istəyir",
               "261": "PUK kodu istəyir"}.get(pin.get("SimState", ""), pin.get("SimState") or "-")
        left = lk.get("SimLockRemainTimes") or "?"
        lock = {"1": f"Kilidli (kod tələb olunur) · qalan cəhd: {left}",
                "0": "Açıq"}.get(lk.get("SimLockEnable", ""), "oxunmadı")
        try:
            level = max(0, min(5, int(st.get("SignalIcon") or 0)))
        except ValueError:
            level = 0
        return {
            "mode": "HiLink", "model": d.get("DeviceName") or "-",
            "imei": d.get("Imei") or "-", "firmware": d.get("SoftwareVersion") or "-",
            "hardware": d.get("HardwareVersion") or "-", "sim": sim,
            "operator": op.get("FullName") or op.get("ShortName") or "-",
            "signal_rssi": sig.get("rssi") or "-", "signal_level": level, "lock": lock,
        }

    def report(self) -> str:
        s = self.snapshot()
        rows = [("Rejim", s["mode"]), ("Model", s["model"]), ("IMEI", s["imei"]),
                ("Firmware", s["firmware"]), ("Hardware", s["hardware"]), ("SIM", s["sim"]),
                ("Operator", s["operator"]),
                ("Siqnal", f'{s["signal_rssi"]} ({s["signal_level"]}/5)'), ("Kilid", s["lock"])]
        return "\n".join(f"{k:<11}: {v}" for k, v in rows)

    def read_sms(self) -> list[dict]:
        out: list[dict] = []
        for page in range(1, 26):
            r = self.post("/api/sms/sms-list",
                          f"<PageIndex>{page}</PageIndex><ReadCount>20</ReadCount><BoxType>1</BoxType>"
                          "<SortType>0</SortType><Ascending>0</Ascending><UnreadPreferred>0</UnreadPreferred>")
            msgs = r.findall(".//Message")
            out += [{"index": m.findtext("Index") or "", "sender": m.findtext("Phone") or "",
                     "time": m.findtext("Date") or "", "text": m.findtext("Content") or ""} for m in msgs]
            if len(msgs) < 20:
                break
        return out

    def delete_index(self, index) -> bool:
        try:
            self.post("/api/sms/delete-sms", f"<Index>{int(index)}</Index>")
            return True
        except HiLinkError:
            return False

    def send_sms(self, number: str, text: str) -> None:
        if not re.fullmatch(r"\+?\d{3,15}", number):
            raise ValueError("Nömrə düzgün deyil (məs. +994501234567)")
        if not 1 <= len(text) <= 300:
            raise ValueError("Mətn 1-300 simvol olmalıdır")
        self.post("/api/sms/send-sms",
                  f"<Index>-1</Index><Phones><Phone>{number}</Phone></Phones><Sca></Sca>"
                  f"<Content>{escape(text)}</Content><Length>{len(text)}</Length><Reserved>1</Reserved>"
                  f"<Date>{datetime.now():%Y-%m-%d %H:%M:%S}</Date>")
        for _ in range(20):   # OK yalnız "qəbul edildi" deməkdir; nəticə ayrıca soruşulur
            time.sleep(1)
            s = self._try("/api/sms/send-status")
            if number in s.get("FailPhone", ""):
                raise RuntimeError("Operator SMS-i qəbul etmədi")
            if number in s.get("SucPhone", ""):
                return
        raise RuntimeError("SMS-in göndərilməsi təsdiqlənmədi. Təkrar göndərməzdən əvvəl yoxlayın")

    def ussd(self, code: str) -> str:
        if not re.fullmatch(r"[*#0-9]+", code):
            raise ValueError("USSD kodu yalnız * # və rəqəmlərdən ibarət olmalıdır")
        self.post("/api/ussd/send", f"<content>{code}</content><codeType>CodeType</codeType><timeout></timeout>")
        for _ in range(30):
            time.sleep(1)
            try:
                text = self.get("/api/ussd/get").findtext("content")
            except HiLinkError as e:
                if e.code != "111019":
                    raise
                continue
            if text:
                return text
        raise RuntimeError("Operatordan cavab gəlmədi")

    def close(self) -> None:
        pass
