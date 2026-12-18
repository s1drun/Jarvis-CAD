import cadquery as cq
import math

p = cq.Workplane("XY").box(50, 20, 3, centered=(True, True, False))
p = p.union(cq.Workplane("XY").workplane(offset=3).circle(4).extrude(15))
result = p.cut(cq.Workplane("XY").pushPoints([(-17, 0), (17, 0)]).circle(2).extrude(3))
