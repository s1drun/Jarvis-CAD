import cadquery as cq
import math


def section(x, half_deck, half_chine, chine_z, keel_z, deck_z=70):
    pts = [(x, 0, keel_z), (x, half_chine, chine_z), (x, half_deck, deck_z), (x, -half_deck, deck_z), (x, -half_chine, chine_z)]
    return cq.Wire.makePolygon([cq.Vector(*p) for p in pts], close=True)


t = math.tan(math.radians(20))
wires = [section(0, 70, 60, 60 * t, 0), section(200, 70, 60, 60 * t, 0), section(350, 62, 50, 50 * t + 4, 4),
         section(450, 38, 26, 26 * t + 18, 18), section(500, 1, 0.6, 62, 58)]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, True))
