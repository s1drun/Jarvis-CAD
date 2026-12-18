import cadquery as cq
import math

c = cq.Workplane("XY").circle(12.5).extrude(15)
c = c.cut(cq.Workplane("XY").box(30, 3, 4, centered=(True, True, False)).translate((0, 0, 11)))
result = c.cut(cq.Workplane("XY").box(3, 30, 4, centered=(True, True, False)).translate((0, 0, 11)))
