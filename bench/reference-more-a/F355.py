import cadquery as cq
import math

b = cq.Workplane("XY").box(40, 15, 12, centered=(True, False, False))
b = b.cut(cq.Workplane("XZ").pushPoints([(-11, 6), (11, 6)]).circle(5).extrude(-5))
result = b.cut(cq.Workplane("XY").center(0, 7.5).circle(2).extrude(12))
