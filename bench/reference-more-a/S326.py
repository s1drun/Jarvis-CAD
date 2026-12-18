import cadquery as cq
import math

o = cq.Workplane("XY").circle(10).extrude(90).union(cq.Workplane("XY").sphere(10))
i = cq.Workplane("XY").circle(8.5).extrude(91).union(cq.Workplane("XY").sphere(8.5))
result = o.cut(i).translate((0, 0, 10))
