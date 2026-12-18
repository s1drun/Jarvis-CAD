import cadquery as cq
import math

b = cq.Workplane("XY").box(95, 30, 22, centered=(True, False, False))
b = b.edges("|X and <Y and >Z").chamfer(8)
result = b.cut(cq.Workplane("XY").box(100, 4, 15, centered=(True, False, False)).translate((0, 18, 7)))
