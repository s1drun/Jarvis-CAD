import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(35, 0).lineTo(35, 2).spline([(12, 5), (5, 12)], includeCurrent=True)
        .lineTo(5, 62).spline([(28, 85), (40, 134)], includeCurrent=True).lineTo(37.5, 134)
        .spline([(25.5, 86), (0, 66.5)], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
