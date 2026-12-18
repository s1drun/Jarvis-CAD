import cadquery as cq
import math

o = [(37.5, 50), (31, 110), (37.5, 170), (30, 195), (15, 205)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(37.5, 0).lineTo(37.5, 30).spline(o, includeCurrent=True).lineTo(15, 220)
        .lineTo(13, 220).lineTo(13, 205))
i = [(28, 194), (35.5, 170), (29, 110), (35.5, 50), (35.5, 30)]
prof = prof.spline(i, includeCurrent=True).lineTo(35.5, 2).lineTo(0, 2).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
