import cadquery as cq
import math

t = cq.Workplane("XY").circle(25).circle(22).extrude(200)
result = t.intersect(cq.Workplane("XY").box(60, 30, 200, centered=(True, False, False)))
