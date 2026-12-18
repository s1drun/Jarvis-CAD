import cadquery as cq
import math

outer = (cq.Workplane("XZ").moveTo(0, 0).lineTo(50, 0).lineTo(50, 5)
         .spline([(30, 25), (11, 40)], includeCurrent=True).lineTo(11, 60).lineTo(0, 60).close())
inner = (cq.Workplane("XZ").moveTo(0, 2).lineTo(48, 2).lineTo(48, 5)
         .spline([(28.5, 24), (9, 38)], includeCurrent=True).lineTo(9, 61).lineTo(0, 61).close())
body = outer.revolve(360, (0, 0, 0), (0, 1, 0)).cut(inner.revolve(360, (0, 0, 0), (0, 1, 0)))
h = cq.Workplane("XY").circle(1).extrude(2)
h = h.union(cq.Workplane("XY").polarArray(15, 0, 360, 6).circle(1).extrude(2))
h = h.union(cq.Workplane("XY").polarArray(30, 0, 360, 12).circle(1).extrude(2))
result = body.cut(h)
