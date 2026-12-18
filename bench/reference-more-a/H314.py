import cadquery as cq
import math

pts = [(40, 0), (40, 6), (30, 10), (14, 18), (11, 40), (17, 48), (11, 56), (9, 90), (16, 100), (10, 110), (12, 128), (20, 135), (20, 150)]
prof = cq.Workplane("XZ").moveTo(0, 0).lineTo(40, 0).lineTo(40, 6).spline(pts[2:-1], includeCurrent=True).lineTo(20, 150).lineTo(0, 150).close()
c = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = c.cut(cq.Workplane("XY").workplane(offset=130).circle(11).extrude(20))
