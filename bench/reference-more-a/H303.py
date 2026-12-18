import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(5, 0).lineTo(75, 0).lineTo(75, 6)
        .spline([(50, 20), (28, 55), (20, 120)], includeCurrent=True).lineTo(5, 120).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
