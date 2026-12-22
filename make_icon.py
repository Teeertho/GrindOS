"""Generate crisp retro-modern pixel arcade icon for GrindOS."""
from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).parent / "assets"


def draw_icon(size: int = 256) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Outer rounded neon frame
    pad = int(size * 0.06)
    rad = int(size * 0.18)
    d.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=rad,
        fill=(13, 15, 26, 255),
        outline=(0, 240, 255, 255),
        width=max(2, int(size * 0.045)),
    )

    # Inner subtle magenta corner accent
    ip = int(size * 0.14)
    d.rounded_rectangle(
        [ip, ip, size - ip, size - ip],
        radius=int(size * 0.12),
        fill=(22, 26, 44, 255),
        outline=(255, 42, 133, 220),
        width=max(1, int(size * 0.02)),
    )

    # Pixel arcade monitor / face grid (10x10 inside)
    grid_x0 = size * 0.22
    grid_y0 = size * 0.25
    cell = (size * 0.56) / 10.0

    def px(gx: int, gy: int, gw: int = 1, gh: int = 1, color=(0, 240, 255, 255)):
        x0 = grid_x0 + gx * cell
        y0 = grid_y0 + gy * cell
        x1 = grid_x0 + (gx + gw) * cell - max(0.5, size * 0.008)
        y1 = grid_y0 + (gy + gh) * cell - max(0.5, size * 0.008)
        d.rectangle([x0, y0, x1, y1], fill=color)

    # Happy determined visor eyes (cyan glow)
    px(1, 2, 2, 2, (0, 240, 255, 255))
    px(7, 2, 2, 2, (0, 240, 255, 255))
    px(1, 2, 1, 1, (220, 255, 255, 255))
    px(7, 2, 1, 1, (220, 255, 255, 255))

    # Lightning bolt / XP power bar across bottom
    px(2, 6, 6, 1, (57, 255, 20, 255))
    px(4, 5, 2, 1, (255, 208, 0, 255))
    px(3, 7, 4, 1, (57, 255, 20, 190))

    # Tiny top-right gold pixel star
    px(8, 0, 1, 1, (255, 208, 0, 255))
    px(1, 0, 1, 1, (255, 42, 133, 255))

    # Pixel scanline shine
    for y in range(ip + 4, size - ip - 4, max(4, int(size * 0.04))):
        d.line([(ip + 4, y), (size - ip - 4, y)], fill=(255, 255, 255, 12), width=1)

    return img


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    base = draw_icon(256)
    base.save(OUT_DIR / "grindos.png")
    base.save(
        OUT_DIR / "grindos.ico",
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    print("Generated", OUT_DIR / "grindos.ico")


if __name__ == "__main__":
    main()
