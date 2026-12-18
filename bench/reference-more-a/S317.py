import cadquery as cq
import math

d = cq.Workplane("XY").circle(30).extrude(5)
for a in (0, 90, 180, 270):
    d = d.cut(cq.Workplane("XY").center(22.5, 0).rect(15.5, 6).extrude(5).rotate((0, 0, 0), (0, 0, 1), a))
result = d
