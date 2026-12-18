import cadquery as cq
import math


def naca00(t, chord, z, n=40):
    pts = []
    for i in range(n + 1):
        x = (1 - math.cos(math.pi * i / n)) / 2
        yt = 5 * t * (0.2969 * math.sqrt(x) - 0.126 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3 - 0.1036 * x ** 4)
        pts.append((x * chord, yt * chord))
    loop = pts[::-1] + [(x, -y) for x, y in pts[1:-1]]
    return cq.Workplane("XY").workplane(offset=z).spline(loop).close().wires().val()


root, tip = naca00(0.12, 150, 0), naca00(0.12, 80, 400)
result = cq.Workplane("XY").add(cq.Solid.makeLoft([root, tip], True))
