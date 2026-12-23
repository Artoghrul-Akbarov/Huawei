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

def run_flash(path, label, log, done):
    if not os.path.exists(FLASHER) or not os.path.exists(path):
        log("XƏTA: lazımi fayllar tapılmadı.\n"); done(); return
    log(f"\n=== {label} ===\nModem axtarılır və yazılır...\n")
    try:
        p = subprocess.Popen([FLASHER, path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             creationflags=0x08000000)  # CREATE_NO_WINDOW
        for raw in iter(p.stdout.readline, b""):
            log(raw.decode("cp866", errors="replace"))
        p.wait()
        if p.returncode == 0:
            log("\nBİTDİ. Modemi çıxarıb yenidən taxın — yeni disk görünəcək.\n")
        else:
            log(f"\nYazma baş tutmadı (kod {p.returncode}). Modem diski qəbul etmədisə, dəyişiklik olmayıb.\n")
    except Exception as e:
        log(f"\nXƏTA: {e}\n")
    done()

class App:
    def __init__(self, root):
        root.title("DiskYaz — modem diski")
        root.geometry("560x560")
        tk.Label(root, text="Modemin diskinə proqramı yaz", font=("Segoe UI", 14, "bold")).pack(pady=(14, 4))
        tk.Message(root, text=INTRO, width=520, justify="left").pack(padx=16)
        self.log = scrolledtext.ScrolledText(root, height=14, font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=16, pady=10)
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
        threading.Thread(target=run_flash, args=(path, label, self._log, self._done), daemon=True).start()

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
