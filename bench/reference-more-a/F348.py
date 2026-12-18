import cadquery as cq
import math

b = cq.Workplane("XY").box(120, 75, 20, centered=(True, False, False))
b = b.union(cq.Workplane("XY").box(120, 50, 40, centered=(True, False, False)).translate((0, 25, 0)))
b = b.union(cq.Workplane("XY").box(120, 25, 60, centered=(True, False, False)).translate((0, 50, 0)))
for i in range(3):
    b = b.cut(cq.Workplane("XY").workplane(offset=20 * (i + 1) - 15).rarray(14, 1, 8, 1).circle(3.25).extrude(15)
              .translate((0, 12.5 + 25 * i, 0)))
result = b
