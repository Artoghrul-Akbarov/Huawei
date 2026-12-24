"""Proqramın ikonu bir yerdə çəkilir: həm saat yanındakı (tray) ikon,
həm pəncərə, həm də .ico faylı eyni şəkli işlədir.
Mavi-indiqo qradiyent üzərində ağ siqnal (modem) işarəsi."""
from __future__ import annotations


def render(size: int = 256):
    """Verilən ölçüdə RGBA PIL Image qaytarır (kənarları hamar, supersampling ilə)."""
    from PIL import Image, ImageDraw, ImageFilter

    S = 4                      # supersampling: əvvəl böyük çək, sonra kiçilt
    n = size * S

    # --- diaqonal qradiyent fon (2x2 künc rənglərini böyüdərək) ---
    corners = Image.new("RGB", (2, 2))
    corners.putdata([
        (74, 134, 255),        # yuxarı-sol  açıq mavi
        (58, 112, 250),        # yuxarı-sağ
        (96, 98, 242),         # aşağı-sol
        (108, 78, 228),        # aşağı-sağ   indiqo
    ])
    bg = corners.resize((n, n), Image.BICUBIC).convert("RGBA")

    # --- künc yuvarlaqlığı (maska) ---
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, n - 1, n - 1), radius=int(n * 0.235), fill=255)

    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    im.paste(bg, (0, 0), mask)

    # --- üstdən yumşaq işıq (həcm hissi) ---
    gloss = Image.new("L", (n, n), 0)
    ImageDraw.Draw(gloss).ellipse((-n * 0.25, -n * 0.72, n * 1.25, n * 0.42), fill=40)
    gloss = gloss.filter(ImageFilter.GaussianBlur(n * 0.03))
    white = Image.new("RGBA", (n, n), (255, 255, 255, 255))
    im = Image.composite(white, im, Image.composite(gloss, Image.new("L", (n, n), 0), mask))

    # --- siqnal işarəsi: aşağı-soldakı nöqtədən sağ-yuxarı açılan qövslər ---
    d = ImageDraw.Draw(im)
    ox, oy = n * 0.32, n * 0.70            # yayım nöqtəsi
    w = n * 0.052                          # xətt qalınlığı
    d.ellipse((ox - w * 1.05, oy - w * 1.05, ox + w * 1.05, oy + w * 1.05), fill="white")
    for r in (0.19, 0.325, 0.46):          # üç qövs
        rr = n * r
        d.arc((ox - rr, oy - rr, ox + rr, oy + rr), 267, 363, fill="white", width=int(w))

    return im.resize((size, size), Image.LANCZOS)


def save_ico(path: str, sizes=(16, 24, 32, 48, 64, 128, 256)) -> None:
    """Çoxölçülü Windows .ico faylı yazır."""
    base = render(max(sizes))
    base.save(path, format="ICO", sizes=[(s, s) for s in sizes])


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "assets/app.ico"
    save_ico(out)
    print("icon written:", out)
