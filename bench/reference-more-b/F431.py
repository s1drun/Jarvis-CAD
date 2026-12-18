import cadquery as cq
r = cq.Workplane("XY").box(120, 60, 25, centered=(True, True, False))
for y in (-30, 30):
    r = r.cut(cq.Workplane("XY").cylinder(130, 7.5, direct=(1, 0, 0)).translate((0, y, 15)))
result = r
