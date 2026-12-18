import cadquery as cq
import math

outer = [(50, 60), (34, 120), (25, 150), (30, 180)]
inner = [(27.5, 180), (22.5, 150), (31.5, 120), (47.5, 60), (32.5, 4)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(35, 0).spline(outer, includeCurrent=True)
        .lineTo(27.5, 180).spline(inner[1:], includeCurrent=True).lineTo(0, 4).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
