import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(18, 0).lineTo(18, 25)
        .spline([(25, 45), (14, 75), (0, 95)], includeCurrent=True, tangents=[(1, 1), (-1, 1)]).close())
f = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = f.cut(cq.Workplane("XY").circle(14.15).extrude(25))
