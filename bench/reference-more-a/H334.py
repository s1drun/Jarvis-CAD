import cadquery as cq
import math

o = [(50, 40), (40, 120), (24, 190), (22.5, 240)]
i = [(20, 240), (21.5, 190), (37.5, 120), (47.5, 40), (40, 4)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(42, 0).spline(o, includeCurrent=True).lineTo(20, 240)
        .spline(i[1:], includeCurrent=True).lineTo(0, 4).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
