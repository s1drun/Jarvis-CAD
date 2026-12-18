import cadquery as cq
import math

c = cq.Workplane("XY").circle(20).extrude(30)
for a in (0, 90, 180, 270):
    c = c.cut(cq.Workplane("YZ").center(0, 15).circle(3).extrude(20).rotate((0, 0, 0), (0, 0, 1), a))
result = c
