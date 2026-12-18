import cadquery as cq
import math

b = cq.Workplane("XY").box(120, 80, 20, centered=(True, True, False))
b = b.cut(cq.Workplane("XY").box(114, 74, 17, centered=(True, True, False)).translate((0, 0, 3)))
result = b.cut(cq.Workplane("XY").rarray(20, 20, 5, 3).circle(2.5).extrude(3))
