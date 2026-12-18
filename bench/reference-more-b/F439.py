import cadquery as cq
r = cq.Workplane("XY").box(300, 40, 10, centered=(True, False, False))
for x in (-120, -60, 0, 60, 120):
    r = r.cut(cq.Workplane("XY").center(x, 25).rect(20, 15, centered=(True, False)).extrude(10))
    r = r.cut(cq.Workplane("XY").center(x, 25).circle(10).extrude(10))
result = r
