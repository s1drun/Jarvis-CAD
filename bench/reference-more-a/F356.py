import cadquery as cq
import math

c = cq.Workplane("XY").circle(14).extrude(20).faces("<Z").edges().fillet(2)
result = c.cut(cq.Workplane("XY").workplane(offset=4).circle(11.15).extrude(16))
