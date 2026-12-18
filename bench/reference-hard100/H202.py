import cadquery as cq


def section(x, half_deck, half_chine, chine_z, keel_z, deck_z=35):
    pts = [(x, 0, keel_z), (x, half_chine, chine_z), (x, half_deck, deck_z), (x, -half_deck, deck_z),
           (x, -half_chine, chine_z)]
    return cq.Wire.makePolygon([cq.Vector(*p) for p in pts], close=True)


wires = [section(0, 45, 40, 10, 0), section(100, 44, 38, 10, 0), section(180, 34, 26, 14, 3),
         section(235, 12, 7, 22, 12), section(250, 0.6, 0.4, 32, 30)]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, True))
