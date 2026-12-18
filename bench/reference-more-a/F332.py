import cadquery as cq
import math

c = cq.Workplane("XY").circle(13).extrude(8)
c = c.cut(cq.Workplane("XY").workplane(offset=3).circle(10.1).extrude(5))
c = c.cut(cq.Workplane("XY").circle(2).extrude(8))
result = c.cut(cq.Workplane("XY").add(cq.Solid.makeCone(4, 2, 2, cq.Vector(0, 0, 0))))
