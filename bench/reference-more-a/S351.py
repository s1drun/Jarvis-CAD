import cadquery as cq
import math

result = cq.Workplane("XY").circle(10).extrude(60).intersect(cq.Workplane("XY").box(16, 30, 60, centered=(True, True, False)))
