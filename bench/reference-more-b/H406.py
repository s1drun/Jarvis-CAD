import cadquery as cq
import math


def naca4(m, p, t, chord, n=40):
    up, lo = [], []
    for i in range(n + 1):
        x = (1 - math.cos(math.pi * i / n)) / 2
        yt = 5 * t * (0.2969 * math.sqrt(x) - 0.126 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3 - 0.1036 * x ** 4)
        if x < p:
            yc, dy = m / p ** 2 * (2 * p * x - x ** 2), 2 * m / p ** 2 * (p - x)
        else:
            yc, dy = m / (1 - p) ** 2 * (1 - 2 * p + 2 * p * x - x ** 2), 2 * m / (1 - p) ** 2 * (p - x)
        th = math.atan(dy)
        up.append(((x - yt * math.sin(th)) * chord, (yc + yt * math.cos(th)) * chord))
        lo.append(((x + yt * math.sin(th)) * chord, (yc - yt * math.cos(th)) * chord))
    return up[::-1] + lo[1:-1]


def wire(pts, z, deg):
    a = math.radians(deg)
    cx = 37.5
    rot = [(cx + (x - cx) * math.cos(a) - y * math.sin(a), (x - cx) * math.sin(a) + y * math.cos(a)) for x, y in pts]
    return cq.Workplane("XY").workplane(offset=z).spline(rot).close().wires().val()


pts = naca4(0.02, 0.4, 0.12, 150)
result = cq.Workplane("XY").add(cq.Solid.makeLoft([wire(pts, 0, 0), wire(pts, 300, -3)], True))
