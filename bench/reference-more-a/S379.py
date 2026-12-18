import cadquery as cq
import math

h = cq.Workplane("XY").circle(20).extrude(3).union(cq.Workplane("XY").workplane(offset=3).polygon(6, 30 / math.cos(math.radians(30))).extrude(10))
result = h.cut(cq.Workplane("XY").circle(8).extrude(13))
