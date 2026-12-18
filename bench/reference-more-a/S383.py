import cadquery as cq
import math

c = cq.Workplane("XY").circle(15).extrude(40).intersect(cq.Workplane("XY").box(40, 20, 40, centered=(True, False, False)))
result = c.cut(cq.Workplane("XZ").center(0, 20).circle(5).extrude(-20))
