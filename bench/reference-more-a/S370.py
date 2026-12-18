import cadquery as cq
import math

b = cq.Workplane("XY").box(120, 60, 30, centered=(True, True, False))
b = b.cut(cq.Workplane("XY").workplane(offset=10).center(-30, 0).circle(20).extrude(20))
result = b.cut(cq.Workplane("XY").workplane(offset=15).center(30, 0).rect(35, 35).extrude(15))
