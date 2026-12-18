import cadquery as cq
import math

b = cq.Workplane("XY").slot2D(100, 30).extrude(5)
b = b.cut(cq.Workplane("XY").center(-42, 0).circle(2.5).extrude(5))
result = b.cut(cq.Workplane("XY").center(25, 0).slot2D(22, 14).extrude(5))
