import cadquery as cq
import math

b = cq.Workplane("XY").box(40, 40, 30, centered=(True, True, False))
v = cq.Workplane("YZ").polyline([(-10, 0), (10, 0), (0, 10)]).close().extrude(25, both=True)
b = b.cut(v)
for x, d in ((-12, 4), (0, 6), (12, 8)):
    b = b.cut(cq.Workplane("XY").center(x, 0).circle(d / 2).extrude(30))
result = b
