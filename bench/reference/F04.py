import cadquery as cq, math
t = 5
base = cq.Workplane("XY").box(70, 80, t, centered=(False, True, False))
lip = cq.Workplane("XY").box(t, 80, 10 + t, centered=(False, True, False))
# back rest: a 5 mm slab leaning back 65 deg from the base, foot near the back of the base
L = 90 / math.sin(math.radians(65))
rest = (cq.Workplane("XZ").center(0, 0)
        .polyline([(0, 0), (t / math.sin(math.radians(65)), 0),
                   (t / math.sin(math.radians(65)) + 90 / math.tan(math.radians(65)), 90),
                   (90 / math.tan(math.radians(65)), 90)]).close()
        .extrude(40, both=True).translate((25, 0, 0)))
result = base.union(lip).union(rest)
