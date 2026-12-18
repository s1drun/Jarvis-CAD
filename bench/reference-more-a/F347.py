import cadquery as cq
import math

b = cq.Workplane("XY").box(100, 20, 25, centered=(True, True, False))
for i, d in enumerate((2, 2.5, 3, 4, 5, 6, 8)):
    b = b.cut(cq.Workplane("XY").workplane(offset=5).center(-36 + 12 * i, 0).circle((d + 0.3) / 2).extrude(20))
result = b
