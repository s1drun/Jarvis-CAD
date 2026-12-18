import cadquery as cq
import math

h = cq.Workplane("XY").polygon(6, 8 / math.cos(math.radians(30))).extrude(25)
h = h.cut(cq.Workplane("XY").circle(1.25).extrude(6))
result = h.cut(cq.Workplane("XY").workplane(offset=19).circle(1.25).extrude(6))
