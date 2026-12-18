import cadquery as cq
import math

p = cq.Workplane("XY").polyline([(0, 0), (80, 0), (80, 20), (20, 20), (20, 80), (0, 80)]).close().extrude(2.5)
pts = [(35, 10), (55, 10), (72, 10), (10, 35), (10, 55), (10, 72)]
for x, y in pts:
    p = p.cut(cq.Workplane("XY").center(x, y).circle(2).extrude(2.5))
    p = p.cut(cq.Workplane("XY").add(cq.Solid.makeCone(2, 4, 2, cq.Vector(x, y, 0.5))))
result = p
