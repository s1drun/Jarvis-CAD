import cadquery as cq
import math

prof = cq.Workplane("YZ").moveTo(0, 0).lineTo(0, 10).spline([(30, 22), (55, 25), (80, 20)], includeCurrent=True).lineTo(80, 0).close()
result = prof.extrude(200, both=True)
