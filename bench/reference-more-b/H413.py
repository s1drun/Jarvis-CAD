import cadquery as cq
import math


def star(z, s, rot):
    pts = []
    for i in range(16):
        r = (60 if i % 2 == 0 else 35) * s
        a = math.radians(i * 22.5 + rot)
        pts.append(cq.Vector(r * math.cos(a), r * math.sin(a), z))
    return cq.Wire.makePolygon(pts, close=True)


result = cq.Workplane("XY").add(cq.Solid.makeLoft([star(0, 1, 0), star(90, 0.9, 22.5), star(180, 0.8, 45)], True))
