import cadquery as cq
import math

n = cq.Workplane("XY").box(20, 16, 4, centered=(True, True, False)).union(
    cq.Workplane("XY").box(20, 8, 4, centered=(True, True, False)).translate((0, 0, 4)))
result = n.cut(cq.Workplane("XY").circle(2.5).extrude(8))
