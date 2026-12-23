"""Zəng səsi körpüsü: modemin PCM səs portu ilə PC-nin mikrofon/dinamiki arasında.

Huawei modemlərində zəng səsi ayrıca bir COM portdan 8 kHz, 16-bit, mono PCM kimi
axır. AT^DDSETEX=2 onu başladır. Körpü həmin portdan oxuyub dinamikə verir və
mikrofondan oxuyub porta yazır. sounddevice kitabxanası yoxdursa (məs. serverdə),
körpü sadəcə işləmir, proqram işləməyə davam edir."""
from __future__ import annotations
import threading
import serial
import serial.tools.list_ports

try:
    import sounddevice as sd
    HAVE_AUDIO = True
except Exception:
    sd = None
    HAVE_AUDIO = False

RATE = 8000       # Huawei səs axını: 8 kHz
FRAME = 320       # 40 ms kadr (16-bit mono)


def voice_ports(exclude: str = "") -> list[dict]:
    """Səs portu ola biləcək Huawei COM portları (AT portundan başqa)."""
    out = []
    for p in serial.tools.list_ports.comports():
        if p.device == exclude:
            continue
        name = (p.description or "").lower()
        if p.vid == 0x12D1 or "huawei" in name or name.startswith("fc - "):
            out.append({"id": p.device, "name": p.description or p.device})
    return out


class Bridge:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = self.muted = False
        self.port = ""              # istifadəçinin seçdiyi port, boş = avtomatik
        self.state = "söndürülü"
        self.ser = None
        self.si = self.so = None
        self._stop = threading.Event()

    def set_port(self, port: str) -> dict:
        self.port = (port or "").strip()
        return self.status()

    def status(self) -> dict:
        return {"supported": HAVE_AUDIO, "active": self.active, "muted": self.muted, "state": self.state,
                "port": self.port, "ports": voice_ports()}

    def start(self, at_port: str) -> None:
        with self.lock:
            if self.active:
                return
            if not HAVE_AUDIO:
                self.state = "bu sistemdə səs kitabxanası yoxdur"
                return
            cands = [self.port] if self.port else [p["id"] for p in voice_ports(at_port)]
            cands = [c for c in cands if c]
            if not cands:
                self.state = "səs portu tapılmadı"
                return
            last = ""
            for port in cands:
                try:
                    self.ser = serial.Serial(port, 115200, timeout=0.1, write_timeout=2)
                    self.so = sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME)
                    self.si = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME)
                    self.so.start()
                    self.si.start()
                    self._stop.clear()
                    threading.Thread(target=self._rx, daemon=True).start()
                    threading.Thread(target=self._tx, daemon=True).start()
                    self.active = True
                    self.state = f"açıq ({port})"
                    return
                except Exception as e:      # port məşğul, səs cihazı yox və s.
                    last = str(e)
                    self._cleanup()
            self.state = f"səs açılmadı ({last[:50]})"

    def _rx(self):
        """Modemdən gələn səsi dinamikə ver."""
        while not self._stop.is_set():
            try:
                data = self.ser.read(FRAME * 2)
                if data:
                    self.so.write(data)
            except Exception:
                break

    def _tx(self):
        """Mikrofondan oxuyub modemə yaz."""
        while not self._stop.is_set():
            try:
                data, _ = self.si.read(FRAME)
                self.ser.write(bytes(len(data)) if self.muted else bytes(data))
            except Exception:
                break

    def stop(self) -> None:
        with self.lock:
            self._stop.set()
            self.active = self.muted = False
            self.state = "söndürülü"
            self._cleanup()

    def _cleanup(self):
        for obj in (self.si, self.so, self.ser):
            try:
                if obj:
                    obj.close()
            except Exception:
                pass
        self.si = self.so = self.ser = None


BRIDGE = Bridge()
