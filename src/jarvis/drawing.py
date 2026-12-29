"""Measuring a drawing the user sent, from its ink: the separate views, each one's box, short/long ratio and place,
and its width along the long side. Handed to the vision model and the CAD model, which build from these numbers
instead of an eye's estimate (live 2026-12-17: a sketch's side view, about 0.07 as high as long, was read as 0.2).

Only for line drawings on a light background: a photo, a dark picture or a busy one gives None, and the picture is
described as before. Pillow and numpy are in the voice extra, imported here when needed."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

MEASURED_HEAD = "Measured from the drawing itself (in pixels, by code):"
_SIDE = 800  # the picture is measured at most this big
_INK = 128  # darker than this is ink
_MAX_INK = 0.15  # more ink than this share of the picture: not a line drawing
_MAX_VIEWS = 6
_STATIONS = 10
_SAME_SCALE = 0.75  # a view's long side under this share of the longest view's: drawn at a different scale


@dataclass(frozen=True)
class View:
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in pixels of the measured picture
    length: float  # the long side, the line's thickness taken off, px
    width: float  # the short side, px
    long_axis: str  # "horizontal" or "vertical"
    where: str  # "left", "right", "top", "bottom", "middle" or a pair ("top left")
    widths: tuple[float, ...]  # the outline's width across the long side at 10 stations, as shares of the widest
    ink: object = field(default=None, compare=False, repr=False)  # the view's ink, long side along the columns
    stroke: float = field(default=0.0, compare=False, repr=False)  # the line's thickness, px

    @property
    def ratio(self) -> float:
        return self.width / self.length if self.length else 0.0


def measure(image) -> list[View] | None:
    """The views of a line drawing, left to right (then top to bottom), or None when it isn't one."""
    try:
        import numpy as np
        from PIL import ImageFilter
    except ImportError:  # no voice extra: no measurements
        return None
    img = image.convert("L")
    img.thumbnail((_SIDE, _SIDE))
    gray = np.asarray(img)
    if gray.size == 0 or float(gray.mean()) < 170:  # dark or a photo: not ink on paper
        return None
    ink = gray < _INK
    share = float(ink.mean())
    if share == 0 or share > _MAX_INK:
        return None
    h, w = ink.shape
    r = max(3, round(max(h, w) * 0.012))
    near = np.asarray(img.point(lambda v: 255 if v < _INK else 0).filter(ImageFilter.MaxFilter(2 * r + 1))) > 0
    labels = _label(near)
    total = int(ink.sum())
    comps = []
    for k in range(1, int(labels.max()) + 1):
        mine = ink & (labels == k)
        count = int(mine.sum())
        if count == 0:
            continue
        ys, xs = np.nonzero(mine)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        diag = ((box[2] - box[0]) ** 2 + (box[3] - box[1]) ** 2) ** 0.5
        if count < total * 0.005 or diag < 0.03 * (h * h + w * w) ** 0.5:
            continue  # a speck
        comps.append([box, mine])
    # A line or an opening drawn inside another view's outline belongs to that view.
    merged = []
    for box, mine in sorted(comps, key=lambda c: -(c[0][2] - c[0][0]) * (c[0][3] - c[0][1])):
        host = next((m for m in merged if _inside(box, m[0])), None)
        if host is not None:
            host[1] = host[1] | mine
        else:
            merged.append([box, mine])
    if not merged or len(merged) > _MAX_VIEWS:
        return None
    views = [_view(box, mine, w, h, len(merged) > 1) for box, mine in merged]
    return sorted(views, key=lambda v: (v.box[0] + v.box[2], v.box[1] + v.box[3]))


def _label(mask) -> "object":
    """Connected regions of a boolean array (4-neighbours), numbered from 1."""
    import numpy as np
    labels = np.zeros(mask.shape, dtype=np.int32)
    h, w = mask.shape
    n = 0
    for y0, x0 in zip(*np.nonzero(mask)):
        if labels[y0, x0]:
            continue
        n += 1
        labels[y0, x0] = n
        todo = deque([(y0, x0)])
        while todo:
            y, x = todo.popleft()
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not labels[yy, xx]:
                    labels[yy, xx] = n
                    todo.append((yy, xx))
    return labels


def _inside(inner, outer) -> bool:
    return inner[0] >= outer[0] and inner[1] >= outer[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def _stroke(mine) -> float:
    """The line's thickness: the median run of ink along the rows and the columns."""
    import numpy as np
    runs = []
    for grid in (mine, mine.T):
        for row in grid:
            if not row.any():
                continue
            d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
            runs.extend((np.nonzero(d == -1)[0] - np.nonzero(d == 1)[0]).tolist())
    return float(np.median(runs)) if runs else 0.0


def _view(box, mine, w, h, several) -> View:
    import numpy as np
    x0, y0, x1, y1 = box
    t = _stroke(mine[y0:y1, x0:x1])
    bw, bh = max(x1 - x0 - t, 1.0), max(y1 - y0 - t, 1.0)
    horizontal = bw >= bh
    sub = mine[y0:y1, x0:x1]
    if not horizontal:
        sub = sub.T  # stations along the long side, widths across it
    n = sub.shape[1]
    spans = []
    for i in range(_STATIONS):
        lo, hi = int(n * (i + 0.25) / _STATIONS), max(int(n * (i + 0.75) / _STATIONS), int(n * (i + 0.25) / _STATIONS) + 1)
        rows = np.nonzero(sub[:, lo:hi].any(axis=1))[0]
        spans.append(float(rows.max() - rows.min() + 1) if rows.size else 0.0)
    widest = max(spans) or 1.0
    cx, cy = (x0 + x1) / 2 / w, (y0 + y1) / 2 / h
    across = "left" if cx < 0.4 else "right" if cx > 0.6 else ""
    up = "top" if cy < 0.33 else "bottom" if cy > 0.67 else ""
    where = " ".join(p for p in (up, across) if p) if several else ""
    return View(box=box, length=max(bw, bh), width=min(bw, bh), long_axis="horizontal" if horizontal else "vertical",
                where=where or "middle", widths=tuple(round(s / widest, 2) for s in spans), ink=sub, stroke=t)


def summary(views: list[View] | None, keep: dict | None = None, hull: bool = True) -> str:
    """The measurements as lines for the models; "" when there are none. `keep`: an update's hull() values from
    the part before, kept (cockpit, wall, seats) where this drawing shows none. `hull`: False leaves out the computed
    hull() call (a plain question: its default size isn't the drawing's)."""
    if not views:
        return ""
    lines = [MEASURED_HEAD]
    for i, v in enumerate(views, 1):
        ends = "left end to right end" if v.long_axis == "horizontal" else "top end to bottom end"
        lines.append(f"- View {i} ({v.where}): {v.length:.0f} x {v.width:.0f} px, long side {v.long_axis}, "
                     f"short/long side {v.ratio:.2f}; widths along the long side at 10 stations, {ends}, as shares "
                     f"of the widest: {', '.join(f'{x:.2f}' for x in v.widths)}")
    ref = max(range(len(views)), key=lambda i: views[i].length)
    for i, v in enumerate(views):
        share = v.length / views[ref].length if views[ref].length else 1.0
        if i != ref and share < _SAME_SCALE:
            lines.append(f"- View {i + 1} is drawn shorter, at {share:.2f} of view {ref + 1}'s length. By default the "
                         f"views share one scale: its short side is {v.width / views[ref].length:.2f} of view "
                         f"{ref + 1}'s long side. Use its own ratio, {v.ratio:.2f}, only if the user says the views "
                         f"are at different scales.")
    vals = hull_values(views) if hull else None
    if vals:
        kept = [k for k in _KEPT if (keep or {}).get(k) and k not in vals]
        for k in kept:
            vals[k] = keep[k]
        if "cockpit" in kept:  # no deeper than this hull allows
            x0, x1, w, d = vals["cockpit"]
            vals["cockpit"] = (x0, x1, w, min(d, round(0.6 * vals["depth"])))
        lines += [HULL_HEAD.format(n=vals["length"]), "  " + hull_call(vals)]
        if kept:
            lines.append(f"Kept from the part before (this drawing doesn't show them): {', '.join(kept)}.")
    return "\n".join(lines)


# --- ready hull() values -------------------------------------------------------------------------------------------
# Every fraction is of the length from the stern (the square, wide end), as hull() takes them. The size is the default
# below unless the user gives one: the same sketch gives the same boat. The views share one scale (the user,
# 2026-12-17: "45 mm, same scale as bottom view"): the depth is the side view's height against the plan's length.

DEFAULT_LENGTH = 500  # mm, a model boat's length when the user gives no size
HULL_HEAD = ("Computed hull() values (fractions of the length from the stern, the square end; length {n} mm by "
             "default, scale every size if the user gives one):")
_PARALLEL = 0.95  # widths within 5 % of the widest are the parallel stretch
_DEADRISE = 15  # degrees, for a bottom view with a keel line down its middle
_ROCKER_BOW, _ROCKER_STERN = 0.85, 0.6  # hull()'s caps, as shares of the depth


def _runs(col):
    """(start, end) of the ink runs down one column."""
    import numpy as np
    d = np.diff(np.concatenate(([0], col.astype(np.int8), [0])))
    return list(zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()))


def _snap(x, step=0.05):
    return round(round(x / step) * step, 2)


def _profile(v):
    """Per column of a view: (outer top, outer bottom, the inner runs), None for an empty column."""
    out = []
    for c in range(v.ink.shape[1]):
        runs = _runs(v.ink[:, c])
        out.append((runs[0][0], runs[-1][1], runs[1:-1]) if runs else None)
    return out


def _lines(v, prof, from_stern):
    """The lines drawn inside a view's outline, end to end along it: (offset across from the outline's centre in px,
    start, end as fractions from the stern), and the crossing pieces: (fraction from the stern, low, high offset)."""
    n = len(prof)
    longs, cross = [], []
    for c, p in enumerate(prof):
        if p is None or not (0.02 * n < c < 0.98 * n):
            continue
        mid = (p[0] + p[1]) / 2
        f = from_stern(c)
        for a, b in p[2]:
            if b - a > 3 * max(v.stroke, 1):
                cross.append((f, a - mid, b - mid))
            else:
                longs.append(((a + b) / 2 - mid, f))
    tol = max(2 * v.stroke, 0.03 * v.width, 2)
    groups = []
    for off, f in sorted(longs):
        if groups and off - groups[-1][0][-1] <= tol:
            groups[-1][0].append(off)
            groups[-1][1].append(f)
        else:
            groups.append(([off], [f]))
    lines = []
    for offs, fs in groups:  # the longest unbroken stretch of each: a stray piece of outline doesn't stretch it
        fs = sorted(fs)
        best, start = (fs[0], fs[0]), fs[0]
        for a, b in zip(fs, fs[1:] + [2.0]):
            if b - a > 0.03:
                best = max(best, (start, a), key=lambda r: r[1] - r[0])
                start = b
        if best[1] - best[0] >= 0.1:
            lines.append((sum(offs) / len(offs), best[0], best[1]))
    return lines, cross


def _covered(pieces, lo, hi) -> float:
    """The share of lo..hi that the pieces (low, high) cover between them."""
    got, reach = 0.0, lo
    for a, b in sorted(pieces):
        a, b = max(a, reach), min(b, hi)
        if b > a:
            got += b - a
            reach = b
    return got / (hi - lo) if hi > lo else 0.0


def hull_values(views) -> dict | None:
    """hull() values read off a drawing of a boat: a plan view (one end pointed) and a side view. None otherwise."""
    if not views or len(views) < 2:
        return None
    plan = max(views, key=lambda v: v.ratio)
    side = min(views, key=lambda v: v.ratio)
    w = plan.widths
    if plan is side or plan.ink is None or min(w[0], w[-1]) > 0.5:
        return None  # no pointed end: not a boat's plan
    prof = _profile(plan)
    n = len(prof)
    bow_first = w[0] < w[-1]  # the pointed end comes first along the columns
    from_stern = (lambda c: 1 - c / n) if bow_first else (lambda c: c / n)
    t = plan.stroke
    span = [max(p[1] - p[0] - t, 0) if p else 0 for p in prof]
    widest = max(span) or 1
    order = sorted(range(n), key=from_stern)  # columns from the stern forward
    inner = order[int(0.02 * n):]
    stern_w = (w[-1] if bow_first else w[0])
    vals: dict = {"length": DEFAULT_LENGTH, "beam": round(DEFAULT_LENGTH * plan.ratio),
                  "depth": round(DEFAULT_LENGTH * side.width / plan.length), "bow": "pointed",
                  "stern": "transom" if stern_w > 0.5 else "pointed"}
    near = [c for c in inner if span[c] >= _PARALLEL * widest]
    run = 0.0
    if near:  # from where the width first comes within 5 % of the widest (past a rounded transom) to where it leaves
        first = inner.index(near[0])
        for k in range(len(near), 0, -1):
            stretch = inner[first:inner.index(near[k - 1]) + 1]
            if sum(span[c] >= _PARALLEL * widest for c in stretch) >= 0.9 * len(stretch):
                run = from_stern(near[k - 1])
                break
    if vals["stern"] == "transom" and run >= 0.15:
        vals["parallel_to"] = min(_snap(run), 0.8)
    else:
        vals["widest_at"] = _snap(from_stern(max(range(n), key=lambda c: span[c])))
    lines, cross = _lines(plan, prof, from_stern)
    centre = max(t, 0.04 * plan.width)
    keel = [ln for ln in lines if abs(ln[0]) <= centre and ln[2] - ln[1] >= 0.5]
    sides = [ln for ln in lines if abs(ln[0]) > centre]
    cockpit = None
    # An opening: two lines along the boat, the same stretch, joined across at both ends.
    for b, a in [(b, a) for b in lines for a in lines if a[0] > b[0]]:
        if abs(a[1] - b[1]) >= 0.05 or abs(a[2] - b[2]) >= 0.05:
            continue
        lo, hi = b[0] + t, a[0] - t

        def closed(f):
            return _covered([(p, q) for g, p, q in cross if abs(g - f) < 0.04], lo, hi) >= 0.7

        if hi > lo and closed(a[1]) and closed(a[2]):
            cockpit = (_snap(min(a[1], b[1])), _snap(max(a[2], b[2])), _snap((a[0] - b[0]) / plan.width),
                       round(0.6 * vals["depth"]))
            keel = [ln for ln in keel if ln is not a and ln is not b]
            sides = [ln for ln in sides if ln is not a and ln is not b]
            break
    if keel:
        vals["deadrise"] = _DEADRISE
        per_side = [ln for ln in sides if ln[0] > 0] or [ln for ln in sides if ln[0] < 0]
        if per_side:
            vals["strakes"] = (min(len(per_side), 4), max(0.1, _snap(max(ln[2] for ln in per_side))))
    vals.update(_side_values(side, vals["depth"]))
    if cockpit:
        vals["cockpit"] = cockpit
    vals["deck"] = "closed"
    return vals


def _side_values(side, depth) -> dict:
    """rocker_bow / rocker_stern (mm) from where the side view's bottom line rises at each end: the bow is the end
    where it rises more. (Lines along the side aren't read: a deck edge and a chine look alike.)"""
    if side.ink is None or side.long_axis != "horizontal":
        return {}
    prof = _profile(side)
    n = len(prof)
    full = [p for p in prof if p]
    if not full:
        return {}
    top, bottom = min(p[0] for p in full), max(p[1] for p in full)
    tall = max(bottom - top - side.stroke, 1)

    def rise(c):
        p = prof[c]
        return 0.0 if p is None else max(0.0, (bottom - p[1]) / tall)

    ends = (rise(int(0.02 * n)), rise(int(0.98 * n) - 1))
    bow, stern = max(ends), min(ends)
    out = {"rocker_bow": _capped(bow, _ROCKER_BOW, depth), "rocker_stern": _capped(stern, _ROCKER_STERN, depth)}
    return out


def _capped(share: float, cap: float, depth: float) -> int:
    """A rocker in whole mm: `share` of the depth, never past hull()'s cap (rounded down), 0 under 5 %."""
    import math
    if share < 0.05:
        return 0
    return math.floor(cap * depth) if share >= cap else min(round(share * depth), math.floor(cap * depth))


_KEPT = ("cockpit", "wall", "seats")  # an update keeps these from the part before when this drawing doesn't show them


def hull_call(vals: dict) -> str:
    """The values as a hull() call, in hull()'s own keyword order."""
    head = f"hull({vals['length']}, {vals['beam']}, {vals['depth']}"
    keys = ("bow", "stern", "parallel_to", "widest_at", "deadrise", "strakes", "rocker_bow", "rocker_stern",
            "wall", "seats", "deck", "cockpit")
    parts = [f"{k}={vals[k]!r}".replace("'", '"') for k in keys if k in vals]
    return head + ", " + ", ".join(parts) + ")"


def scale_reading(views) -> str | None:
    """When the views are drawn at different lengths: how the height was read (one shared scale, at the plan's), as
    a clause for what Jarvis says; None when there is nothing to say. The plan is a bottom view when it shows a keel
    line, a top view when it shows an opening."""
    if not views or len(views) < 2:
        return None
    longest = max(v.length for v in views)
    if all(v.length >= _SAME_SCALE * longest for v in views):
        return None
    vals = hull_values(views) or {}
    name = "bottom view" if "deadrise" in vals else "top view" if "cockpit" in vals else "plan view"
    return f"the height taken at the {name}'s scale"
