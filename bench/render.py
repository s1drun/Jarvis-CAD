"""Pictures for a bench run: one PNG per part (PyVista, off screen) and one contact sheet.

  python bench/render.py OUTDIR      (run_bench.py calls this itself at the end)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

TILE = 360
COLS = 6


def render_part(stl: Path, png: Path, size: int = TILE * 2) -> None:
    import pyvista as pv

    mesh = pv.read(str(stl))
    pl = pv.Plotter(off_screen=True, window_size=(size, size))
    pl.set_background("white")
    pl.add_mesh(mesh, color="#9db4c9", smooth_shading=False, show_edges=False, specular=0.3)
    edges = mesh.extract_feature_edges(feature_angle=35, boundary_edges=True, non_manifold_edges=False,
                                       manifold_edges=False)
    if edges.n_points:
        pl.add_mesh(edges, color="#2b3a4a", line_width=1.5)
    pl.view_isometric()
    pl.reset_camera()
    pl.camera.zoom(0.9)
    pl.show_axes()
    pl.screenshot(str(png))
    pl.close()


def contact_sheet(results: list[dict], outdir: Path, title: str) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    rows = (len(results) + COLS - 1) // COLS
    head = 40
    sheet = Image.new("RGB", (COLS * TILE, head + rows * TILE), "white")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("arial.ttf", 18)
        small = ImageFont.truetype("arial.ttf", 13)
    except OSError:
        font = small = ImageFont.load_default()
    draw.text((10, 10), title, fill="black", font=font)
    for i, r in enumerate(results):
        x, y = (i % COLS) * TILE, head + (i // COLS) * TILE
        png = outdir / r["id"] / "part.png"
        if png.exists():
            img = Image.open(png).convert("RGB").resize((TILE - 8, TILE - 8))
            sheet.paste(img, (x + 4, y + 4))
        else:
            label = "honest no" if r.get("refused") else "no part"
            draw.text((x + TILE // 2 - 40, y + TILE // 2), label, fill="gray", font=font)
        color = "#1a8f3a" if r["passed"] else "#c62828"
        draw.rectangle([x + 2, y + 2, x + TILE - 3, y + TILE - 3], outline=color, width=4)
        tag = f"{r['id']} {'PASS' if r['passed'] else 'FAIL'}  r{r['repairs']}  {r['seconds']:.0f}s"
        draw.rectangle([x + 4, y + 4, x + 4 + 8 * len(tag) + 10, y + 26], fill=color)
        draw.text((x + 9, y + 6), tag, fill="white", font=small)
        m = r.get("metrics")
        if m:
            dims = " x ".join(f"{v:.1f}" for v in m["bbox"])
            draw.text((x + 9, y + TILE - 24), dims + " mm", fill="black", font=small)
    out = outdir / "contact_sheet.png"
    sheet.save(out)
    return out


def main(argv: list[str]) -> int:
    outdir = Path(argv[1])
    data = json.loads((outdir / "results.json").read_text(encoding="utf-8"))
    results = data["results"]
    for r in results:
        if not r.get("part_dir"):
            continue
        stl = outdir / r["part_dir"] / "part.stl"
        try:
            render_part(stl, outdir / r["id"] / "part.png")
        except Exception as e:  # one bad mesh must not stop the others
            print(f"{r['id']}: picture failed: {e}", file=sys.stderr)
    meta = data["meta"]
    s = data["summary"]
    sheet = contact_sheet(results, outdir, f"{meta['label']} ({meta['style']}): {s['passed']}/{s['n']} passed")
    print(f"contact sheet: {sheet}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
