import cadquery as cq
import math

r = cq.Workplane("XY").circle(12.5).extrude(80)
result = r.cut(cq.Workplane("XY").workplane(offset=38.5).circle(12.5).circle(10.5).extrude(3))
