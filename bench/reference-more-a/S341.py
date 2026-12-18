import cadquery as cq
import math

result = cq.Workplane("XY").circle(40).extrude(5).union(cq.Workplane("XY").circle(15).extrude(20))
