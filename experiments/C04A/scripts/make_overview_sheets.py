"""Build overview contact sheets for the C-04A motion-range grid."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import c04a_common as c

FIG = c.EXP / "figures"
FIG.mkdir(exist_ok=True)
FONT = "C:/Windows/Fonts/msyh.ttc"


def font(size=18):
    try:
        return ImageFont.truetype(FONT, size)
    except Exception:
        return ImageFont.load_default()


def sheet(items, cols, path, tile=(460, 293), label_h=28, title=None, title_h=36):
    f = font(16)
    ft = font(20)
    rows = (len(items) + cols - 1) // cols
    top = title_h if title else 0
    W = cols * tile[0]
    H = top + rows * (tile[1] + label_h) + 8
    im = Image.new("RGB", (W, H), (18, 18, 18))
    d = ImageDraw.Draw(im)
    if title:
        d.text((10, 6), title, font=ft, fill=(240, 240, 240))
    for i, (label, file) in enumerate(items):
        r, col = divmod(i, cols)
        x = col * tile[0]
        y = top + r * (tile[1] + label_h)
        img = Image.open(file).convert("RGB").resize(tile, Image.LANCZOS)
        im.paste(img, (x, y))
        d.text((x + 6, y + tile[1] + 4), label, font=f, fill=(230, 230, 230))
    im.save(path)
    print("saved", path, im.size)


def main():
    for sample in c.SAMPLES:
        def file(name):
            return c.RENDERS / f"{sample}__{name}.png"
        horiz = [("初始 0%", file("base"))]
        for t in ("1", "2", "3", "5"):
            horiz.append((f"左 {t}%", file(f"grid_h_left_{t}pct")))
        row2 = [("初始 0%", file("base"))]
        for t in ("1", "2", "3", "5"):
            row2.append((f"右 {t}%", file(f"grid_h_right_{t}pct")))
        sheet(horiz + row2, 5, FIG / f"{sample}__overview_horizontal.png", title=f"{sample} 水平环绕对照")
        vert = [("初始 0%", file("base"))]
        for t in ("1", "2", "3", "5"):
            vert.append((f"上摇 {t}%", file(f"grid_v_pitchpos_{t}pct")))
        row2 = [("初始 0%", file("base"))]
        for t in ("1", "2", "3", "5"):
            row2.append((f"下摇 {t}%", file(f"grid_v_pitchneg_{t}pct")))
        sheet(vert + row2, 5, FIG / f"{sample}__overview_vertical.png", title=f"{sample} 垂直环绕对照")

        traj = []
        for t in ("2", "3"):
            for p in ("P0", "P1", "P2", "P3", "P4"):
                traj.append((f"{p} {t}%", file(f"traj_{p}_{t}pct")))
        sheet(traj, 5, FIG / f"{sample}__trajectory_p0_p4.png", title=f"{sample} P0–P4 轨迹对照（上 2%，下 3%）")


if __name__ == "__main__":
    main()
