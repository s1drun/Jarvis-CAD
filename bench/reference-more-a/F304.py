import cadquery as cq
import math

head = cq.Workplane("XY").workplane(offset=18).circle(17.5).extrude(12).edges(">Z").fillet(4)
stem = cq.Workplane("XY").circle(7.5).extrude(18.5)
result = head.union(stem).cut(cq.Workplane("XY").circle(2).extrude(15))
