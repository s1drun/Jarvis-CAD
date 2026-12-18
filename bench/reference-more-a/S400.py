import cadquery as cq
import math

t = cq.Workplane("XY").circle(25).circle(22).extrude(120)
result = t.cut(cq.Workplane("XZ").pushPoints([(0, 20 + 20 * i) for i in range(5)]).circle(4).extrude(-30))
