import cadquery as cq
import math

b = cq.Workplane("XY").box(80, 80, 8, centered=(True, True, False))
b = b.cut(cq.Workplane("XY").box(76, 76, 6, centered=(True, True, False)))
b = b.union(cq.Workplane("XY").pushPoints([(-30, 0), (30, 0)]).circle(3.5).extrude(7))
result = b.cut(cq.Workplane("XY").pushPoints([(-30, 0), (30, 0)]).circle(1.75).extrude(8))
