import cadquery as cq
import math

r = cq.Workplane("XY").circle(7.5).extrude(100)
result = r.cut(cq.Workplane("XZ").center(0, 80).slot2D(25, 4, 90).extrude(10, both=True))
