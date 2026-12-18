import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(10, 0).lineTo(10, 25)
        .spline([(24, 32), (27.5, 42), (22, 55), (0, 60)], includeCurrent=True).close())
k = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = k.cut(cq.Workplane("XY").rect(8, 8).extrude(30))
