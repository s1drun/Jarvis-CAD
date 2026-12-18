import cadquery as cq
import math

s = cq.Workplane("XY").box(300, 3, 60, centered=(True, True, False))
for x in (-90, -30, 30, 90):
    s = s.cut(cq.Workplane("XY").box(3.2, 5, 30, centered=(True, True, False)).translate((x, 0, 30)))
result = s
