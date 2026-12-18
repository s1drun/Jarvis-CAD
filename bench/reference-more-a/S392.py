import cadquery as cq
import math

result = cq.Workplane("XY").box(25, 25, 25, centered=(True, True, False)).union(cq.Workplane("XY").sphere(12.5).translate((0, 0, 25)))
