import cadquery as cq
import math

result = cq.Workplane("XY").sphere(25).intersect(cq.Workplane("XY").box(60, 60, 60, centered=(True, True, False)).translate((0, 0, -20)))
