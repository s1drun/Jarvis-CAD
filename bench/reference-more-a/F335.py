import cadquery as cq
import math

b = cq.Workplane("XY").box(400, 80, 18, centered=(True, True, False))
b = b.union(cq.Workplane("XY").workplane(offset=18).rarray(80, 1, 5, 1).circle(10).extrude(60))
result = b.cut(cq.Workplane("XY").pushPoints([(-185, 0), (185, 0)]).circle(2.5).extrude(18))
