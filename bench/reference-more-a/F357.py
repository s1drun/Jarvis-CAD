import cadquery as cq
import math

b = cq.Workplane("XY").rect(100, 100).workplane(offset=80).rect(80, 80).loft()
result = b.cut(cq.Workplane("XY").workplane(offset=60).circle(27.5).extrude(20))
