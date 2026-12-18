import cadquery as cq
import math

c = cq.Workplane("XY").polygon(6, 30 / math.cos(math.radians(30))).extrude(20)
result = c.cut(cq.Workplane("XY").circle(10.75).extrude(15))
