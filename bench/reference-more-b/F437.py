import cadquery as cq
plate = cq.Workplane("XY").box(50, 4, 20, centered=(True, False, False))
ring = cq.Workplane("XY").center(0, 16.5).circle(16.5).circle(12.5).extrude(20)
ring = ring.cut(cq.Workplane("XY").box(20, 30, 20, centered=(True, False, False)).translate((0, 16.5, 0)))
r = plate.union(ring)
for x in (-20, 20):
    r = r.cut(cq.Workplane("XY").cylinder(10, 2, direct=(0, 1, 0)).translate((x, 2, 10)))
result = r
