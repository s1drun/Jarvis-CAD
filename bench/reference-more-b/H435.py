import cadquery as cq
r = cq.Workplane("XY").circle(5).extrude(150)
step = cq.Workplane("XY").box(40, 15, 3, centered=(False, True, False))
for i in range(12):
    r = r.union(step.translate((0, 0, 12 * (i + 1) - 3)).rotate((0, 0, 0), (0, 0, 1), 30 * i))
result = r
