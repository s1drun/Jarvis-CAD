import cadquery as cq
import math

p = cq.Workplane("XY").circle(50).extrude(6).intersect(cq.Workplane("XY").box(100, 50, 6, centered=(True, False, False)))
result = p.cut(cq.Workplane("XY").center(0, 15).circle(5).extrude(6))
