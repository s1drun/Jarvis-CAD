import cadquery as cq
import math

o = [(55, 80), (50, 140), (45, 180)]
i = [(42, 180), (47, 140), (52, 80), (47, 5)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(50, 0).spline(o, includeCurrent=True).lineTo(42, 180)
        .spline(i[1:], includeCurrent=True).lineTo(0, 5).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
