import cadquery as cq
import math

b = cq.Workplane("XY").circle(11).extrude(3).union(cq.Workplane("XY").circle(7).extrude(20))
result = b.cut(cq.Workplane("XY").circle(5).extrude(20))
