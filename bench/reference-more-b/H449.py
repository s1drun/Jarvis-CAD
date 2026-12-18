import cadquery as cq
import math


def star(z, ro, ri):
    pts = []
    for i in range(48):
        r = ro if i % 2 == 0 else ri
        a = math.radians(i * 7.5)
        pts.append(cq.Vector(r * math.cos(a), r * math.sin(a), z))
    return cq.Wire.makePolygon(pts, close=True)


outer = cq.Solid.makeLoft([star(0, 75, 69), star(120, 50, 46)], True)
inner = cq.Solid.makeLoft([star(0, 73.6, 67.8), star(120, 48.6, 44.8)], True)
result = cq.Workplane("XY").add(outer).cut(cq.Workplane("XY").add(inner))
