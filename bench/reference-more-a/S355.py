import cadquery as cq
import math

c = cq.Workplane("XY").circle(20).extrude(25).cut(cq.Workplane("XY").box(50, 8, 10, centered=(True, True, False)).translate((0, 0, 15)))
result = c.cut(cq.Workplane("XY").circle(3).extrude(25))
