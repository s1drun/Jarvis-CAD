import cadquery as cq
import math

b = cq.Workplane("XY").box(200, 100, 40, centered=(True, True, False))
w = 64.0
for i in range(3):
    x = -98 + w / 2 + i * (w + 2)
    b = b.cut(cq.Workplane("XY").box(w, 96, 38, centered=(True, True, False)).translate((x, 0, 2)))
result = b
