import cadquery as cq
import math

b = cq.Workplane("XY").box(30, 25, 40, centered=(True, False, False))
b = b.cut(cq.Workplane("XY").box(32, 18, 6.5, centered=(True, False, True)).translate((0, 7, 20)))
result = b.cut(cq.Workplane("XZ").pushPoints([(0, 8), (0, 32)]).circle(2.25).extrude(-25))
