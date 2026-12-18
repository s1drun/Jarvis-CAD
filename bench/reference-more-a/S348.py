import cadquery as cq
import math

w = cq.Workplane("XY").circle(20).circle(8.5).extrude(4)
result = w.cut(cq.Workplane("XY").box(25, 17, 4, centered=(False, True, False)))
