import cadquery as cq
r = cq.Workplane("XY").box(80, 25, 20, centered=(True, True, False))
for i, d in enumerate([2.5, 3, 3.5, 4.5, 5.5, 6.5]):
    r = r.cut(cq.Workplane("XY").workplane(offset=5).center(-30 + 12 * i, 0).circle(d / 2).extrude(15))
result = r
