import cadquery as cq
import math

back = cq.Workplane("XY").box(25, 4, 40, centered=(True, False, False))
pegs = cq.Workplane("XZ").pushPoints([(0, 7.5), (0, 32.5)]).circle(2.75).extrude(6)
arm = cq.Workplane("XY").box(8, 60, 8, centered=(True, False, False)).translate((0, 4, 16))
result = back.union(pegs).union(arm)
