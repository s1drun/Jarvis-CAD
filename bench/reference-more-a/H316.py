import cadquery as cq
import math

outer = cq.Workplane("XZ").moveTo(0, 0).lineTo(12, 0).lineTo(12, 18).spline([(9, 40), (6, 60)], includeCurrent=True).lineTo(0, 60).close()
body = outer.revolve(360, (0, 0, 0), (0, 1, 0))
bore = cq.Workplane("XZ").moveTo(0, -1).lineTo(10, -1).lineTo(10, 15).lineTo(2, 45).lineTo(2, 61).lineTo(0, 61).close()
result = body.cut(bore.revolve(360, (0, 0, 0), (0, 1, 0)))
