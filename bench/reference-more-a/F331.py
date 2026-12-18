import cadquery as cq
import math

c = cq.Workplane("XY").circle(47.5).extrude(7)
c = c.cut(cq.Workplane("XY").workplane(offset=5).circle(44.5).extrude(2))
result = c.faces("<Z").edges().chamfer(1)
