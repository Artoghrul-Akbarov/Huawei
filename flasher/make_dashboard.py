"""Modemin disk obrazını (dashboard.iso) və yazıla bilən konteyneri (dashboard.bin) yığır.
İşlədilməsi:  python make_dashboard.py <HuaweiModem.exe yolu> <çıxış qovluğu>
Konteyner Huawei-nin orijinal …769 diskinin başlıq+imza şablonundan istifadə edir (tmpl/)."""
import sys, os, io, struct, math, pathlib

HERE = pathlib.Path(__file__).parent
T = HERE / "tmpl"

def crc16(d, _t=[]):
    if not _t:
        for i in range(256):
            c = i
            for _ in range(8): c = (c >> 1) ^ 0x8408 if c & 1 else c >> 1
            _t.append(c)
    c = 0xffff
    for b in d: c = (c >> 8) ^ _t[(c ^ b) & 255]
    return c ^ 0xffff

def build_iso(exe, driver, out):
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=3, joliet=3, vol_ident="MODEM_PANEL", sys_ident="WIN32")
    def add(data, name, jol):
        iso.add_fp(io.BytesIO(data), len(data), f"/{name}", joliet_path=f"/{jol}")
    autorun = b"[AutoRun]\r\nopen=HuaweiModem.exe\r\nicon=HuaweiModem.exe,0\r\nlabel=Modem Paneli\r\naction=Modem Panelini ac\r\n\r\n[Content]\r\nMusicFiles=false\r\nPictureFiles=false\r\nVideoFiles=false\r\n"
    oxu = b"HuaweiModem - modem paneli\r\nDisk acilanda proqram ozu baslayir.\r\nPortlar gorunmurse driver qovlugundaki Setup faylini qurun.\r\n"
    add(open(exe, "rb").read(), "HUAWEIM.EXE;1", "HuaweiModem.exe")
    add(autorun, "AUTORUN.INF;1", "AutoRun.inf")
    add(oxu, "OXU.TXT;1", "oxu.txt")
    iso.add_directory("/DRIVER", joliet_path="/driver")
    add(open(driver, "rb").read(), "DRIVER/SETUP.EXE;1", "driver/HUAWEI_DataCard_Driver_Setup.exe")
    iso.write(out); iso.close()
    return open(out, "rb").read()

def build_bin(iso_bytes, out):
    prefix = (T / "prefix.bin").read_bytes()
    input_seg = (T / "input_seg.bin").read_bytes()
    hdr = bytearray((T / "cdrom_hdr.bin").read_bytes())      # 98 bayt pheader
    sig = (T / "sig.bin").read_bytes()
    body = iso_bytes + sig
    blocksize = struct.unpack_from("<I", hdr, 94)[0]
    csize = math.ceil(len(body) / blocksize)
    crcb = bytearray()
    for i in range(csize):
        crcb += struct.pack("<H", crc16(body[i*blocksize:(i+1)*blocksize]))
    struct.pack_into("<I", hdr, 24, len(body))               # psize
    struct.pack_into("<I", hdr, 4, 98 + len(crcb))           # hdsize
    struct.pack_into("<H", hdr, 92, 0)
    struct.pack_into("<H", hdr, 92, crc16(hdr))              # başlıq CRC
    out_bytes = bytearray(prefix) + input_seg
    while len(out_bytes) & 3: out_bytes += b"\0"
    out_bytes += bytes(hdr) + bytes(crcb) + body
    while len(out_bytes) & 3: out_bytes += b"\0"
    out_bytes += (T / "filetail.bin").read_bytes()
    pathlib.Path(out).write_bytes(out_bytes)
    return bytes(out_bytes)

if __name__ == "__main__":
    exe = sys.argv[1] if len(sys.argv) > 1 else "dist/HuaweiModem.exe"
    outdir = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else ".")
    outdir.mkdir(parents=True, exist_ok=True)
    driver = HERE / "driver_setup.exe"
    iso = build_iso(exe, driver, str(outdir / "dashboard.iso"))
    b = build_bin(iso, str(outdir / "dashboard.bin"))
    limit = 44225094
    print(f"dashboard.iso {len(iso)}  dashboard.bin {len(b)}  (disk limiti {limit}, {'OK' if len(iso)<=limit else 'ÇOX BÖYÜK'})")
