import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(20.5, 0).lineTo(22.5, 0).spline([(25, 30), (17.5, 65)], includeCurrent=True)
        .threePointArc((12.4, 76.3), (0, 80)).lineTo(0, 78).threePointArc((11, 74.5), (15.5, 64.5))
        .spline([(23, 30), (20.5, 0)], includeCurrent=True).close())
body = prof.revolve(360, (0, 0, 0), (0, 1, 0))
h = cq.Workplane("XY").circle(0.75).extrude(90).union(cq.Workplane("XY").polarArray(6, 0, 360, 4).circle(0.75).extrude(90))
result = body.cut(h.translate((0, 0, 60)))
