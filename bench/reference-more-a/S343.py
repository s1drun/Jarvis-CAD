import cadquery as cq
import math

c = cq.Workplane("XY").circle(15).extrude(12)
result = c.cut(cq.Workplane("XY").workplane(offset=6).polygon(6, 13 / math.cos(math.radians(30))).extrude(6))
