import cadquery as cq
import math

result = cq.Workplane("XY").circle(25).extrude(40).intersect(cq.Workplane("XY").box(40, 40, 40, centered=(True, True, False)))
