import cadquery as cq
import math

result = cq.Workplane("XY").circle(5).extrude(70).union(cq.Workplane("XY").sphere(8).translate((0, 0, 70)))
