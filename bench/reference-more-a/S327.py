import cadquery as cq
import math

result = cq.Workplane("XY").sphere(35).intersect(cq.Workplane("XY").box(80, 80, 40, centered=(True, True, False)))
