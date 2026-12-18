import cadquery as cq
import math

t = cq.Workplane("XY").circle(11).circle(9).extrude(50)
result = t.cut(cq.Workplane("XY").box(3, 15, 50, centered=(True, False, False)))
