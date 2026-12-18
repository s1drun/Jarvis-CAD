import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(11, 0).lineTo(11, 10).lineTo(10, 10)
        .spline([(14, 55), (11, 100)], includeCurrent=True)
        .threePointArc((7.8, 107.8), (0, 111)).close())
h = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = h.cut(cq.Workplane("XY").rect(5, 5).extrude(50))
