import cadquery as cq
import math


def sec(deg, radial, width):
    t = math.radians(deg)
    c = cq.Vector(30 - 30 * math.cos(t), 0, -30 * math.sin(t))
    rd = cq.Vector(-math.cos(t), 0, -math.sin(t))
    y = cq.Vector(0, 1, 0)
    pts = [c + rd * (sr * radial / 2) + y * (sy * width / 2) for sr, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
    return cq.Wire.makePolygon(pts, close=True)


outer = cq.Solid.makeLoft([sec(0, 20, 15), sec(45, 12, 15), sec(90, 4, 15)], False)
inner = cq.Solid.makeLoft([sec(0, 18, 13), sec(45, 10, 13), sec(90, 2, 13)], False)
result = cq.Workplane("XY").add(outer).cut(cq.Workplane("XY").add(inner))
