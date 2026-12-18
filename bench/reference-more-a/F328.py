import cadquery as cq
import math

b = cq.Workplane("XY").box(150, 80, 120, centered=(True, True, False))
result = b.cut(cq.Workplane("XY").workplane(offset=20).rarray(25, 1, 5, 1).rect(2.5, 30).extrude(100))
