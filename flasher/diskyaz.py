"""DiskYaz — modemin öz diskinə (dashboard) proqramı yazan bir düyməli alət.
İçində balong_flash.exe və dashboard.bin olur. Yazıcı motoru: balong_flash (forth32, GPLv3).
Yalnız diskin (CDROMISO) hissəsinə toxunur; modemin proşivkasına dəymir."""
import os, sys, subprocess, threading

def res(name):
    """PyInstaller onefile-da qoşulmuş fayl, yoxsa yanındakı fayl."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.argv[0])))
    p = os.path.join(base, name)
    return p if os.path.exists(p) else os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), name)

FLASHER = res("balong_flash.exe")
IMAGE = res("dashboard.bin")
# "Orijinalı geri yüklə" üçün exe yanına original.bin qoyula bilər
ORIG = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "original.bin")

INTRO = (
    "Bu alət proqramı modemin öz diskinə yazır.\n"
    "Yazılandan sonra modemi istənilən kompüterə taxanda disk açılıb proqramı işə salır.\n\n"
    "ƏVVƏLCƏ:\n"
    "1. Modem Paneli proqramını tam bağlayın (saat yanındakı ikona sağ klik → Çıxış).\n"
    "2. Modemin USB-yə taxılı olduğundan əmin olun.\n"
    "3. Yazma gedərkən modemi çıxarmayın.\n\n"
    "Qeyd: yalnız disk hissəsinə yazılır, zəng/internet hissəsinə dəyilmir. "
    "Nəsə alınmasa, orijinal diski geri yükləmək olar."
)

NO_WINDOW = 0x08000000

def huawei_ports():
    """Huawei (VID_12D1) COM portlarının nömrələrini qaytarır."""
    ps = (r"Get-CimInstance Win32_PnPEntity | "
          r"Where-Object { $_.PNPDeviceID -like 'USB\VID_12D1*' -and $_.Name -match '\(COM\d+\)' } | "
          r"ForEach-Object { if ($_.Name -match '\(COM(\d+)\)') { $Matches[1] } }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW).stdout
        return [n for n in (l.strip() for l in out.splitlines()) if n.isdigit()]
    except Exception:
        return []

def flash_one(path, port, log):
    """Bir portda cəhd. Qaytarır: 'ok' | 'rejected' | 'noport' | 'fail'."""
    out = []
    try:
        p = subprocess.Popen([FLASHER, "-p" + str(port), path],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        for raw in iter(p.stdout.readline, b""):
            t = raw.decode("cp866", errors="replace"); out.append(t); log(t)
        p.wait()
    except Exception as e:
        log(f"\nXƏTA: {e}\n"); return "fail"
    s = "".join(out)
    if "Отвергнут" in s or "Ошибка" in s:      # modem qəbul etmədi
        return "rejected"
    if "100%" in s or "записано" in s:          # həqiqətən yazıldı
        return "ok"
    if "не обнаружен" in s or "не открывается" in s or "не в режиме" in s.lower():
        return "noport"
    return "fail"

def run_flash(path, label, port, log, done):
    if not os.path.exists(FLASHER) or not os.path.exists(path):
        log("XƏTA: lazımi fayllar tapılmadı.\n"); done(); return
    log(f"\n=== {label} ===\n")
    ports = [port] if port else huawei_ports()
    if not ports:
        log("Modem portu tapılmadı. Modem taxılıdırmı? Modem Paneli bağlıdırmı?\n"
            "Portu əl ilə yazıb yenidən cəhd edin (Modem Panelində göstərilən nömrə).\n"); done(); return
    log("Yoxlanan portlar: COM" + ", COM".join(ports) + "\n")
    res = "noport"
    for pt in ports:
        log(f"\n--- COM{pt} ---\n")
        res = flash_one(path, pt, log)
        if res in ("ok", "rejected"):
            break
    if res == "ok":
        log("\n✓ YAZILDI. Modemi çıxarıb yenidən taxın — yeni disk görünəcək.\n")
    elif res == "rejected":
        log("\n✗ Modem bu diski QƏBUL ETMƏDİ (imza yoxlaması). Modemə heç nə yazılmadı — təhlükə yoxdur.\n")
    elif res == "noport":
        log("\n✗ Yazma portu tapılmadı. Modem yazma rejiminə keçmədi. Heç nə yazılmadı.\n"
            "Firmware-i necə yazmışdınızsa, həmin üsul/port lazımdır.\n")
    else:
        log("\n✗ Yazma baş tutmadı. Modemə dəyişiklik olmadı.\n")
    done()

class App:
    def __init__(self, root):
        root.title("DiskYaz — modem diski")
        root.geometry("560x560")
        tk.Label(root, text="Modemin diskinə proqramı yaz", font=("Segoe UI", 14, "bold")).pack(pady=(14, 4))
        tk.Message(root, text=INTRO, width=520, justify="left").pack(padx=16)
        self.log = scrolledtext.ScrolledText(root, height=14, font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=16, pady=10)
        pf = tk.Frame(root); pf.pack(pady=(0, 2))
        tk.Label(pf, text="COM port (boş = avtomatik):").pack(side="left")
        self.port = tk.Entry(pf, width=6); self.port.pack(side="left", padx=6)
        bar = tk.Frame(root); bar.pack(pady=(0, 12))
        self.write = tk.Button(bar, text="Proqramı modemə yaz", width=24, height=2,
                               bg="#0a7cff", fg="white", font=("Segoe UI", 10, "bold"), command=self.do_write)
        self.write.pack(side="left", padx=6)
        self.restore = tk.Button(bar, text="Orijinalı geri yüklə", width=20, height=2, command=self.do_restore)
        self.restore.pack(side="left", padx=6)
        self.root = root

    def _log(self, t):
        self.root.after(0, lambda: (self.log.insert("end", t), self.log.see("end")))

    def _done(self):
        self.root.after(0, lambda: (self.write.config(state="normal"), self.restore.config(state="normal")))

    def _start(self, path, label):
        self.write.config(state="disabled"); self.restore.config(state="disabled")
        port = "".join(c for c in self.port.get() if c.isdigit())
        threading.Thread(target=run_flash, args=(path, label, port, self._log, self._done), daemon=True).start()

    def do_write(self):
        if messagebox.askyesno("Təsdiq", "Modem Paneli bağlıdır və modem taxılıdır?\nYazmağa başlayaq?"):
            self._start(IMAGE, "Proqram diskə yazılır")

    def do_restore(self):
        if not os.path.exists(ORIG):
            messagebox.showinfo("Orijinal tapılmadı",
                "Orijinal diski geri yükləmək üçün 'original.bin' faylını bu proqramın yanına qoyun.")
            return
        if messagebox.askyesno("Təsdiq", "Modemin orijinal diskini geri yazaq?"):
            self._start(ORIG, "Orijinal disk geri yüklənir")

def main():
    if "--selftest" in sys.argv:
        ok = os.path.exists(FLASHER) and os.path.exists(IMAGE)
        print("selftest", "OK" if ok else "FAIL", FLASHER, IMAGE)
        sys.exit(0 if ok else 1)
    global tk, scrolledtext, messagebox
    import tkinter as tk
    from tkinter import scrolledtext, messagebox
    root = tk.Tk(); App(root); root.mainloop()

if __name__ == "__main__":
    main()
