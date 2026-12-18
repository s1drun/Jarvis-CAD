import cadquery as cq
import math

pts = []
for i in range(61):
    a = 2 * math.pi * i / 60
    r = 20 + 15 * i / 60
    pts.append((r * math.cos(a), r * math.sin(a)))
cam = cq.Workplane("XY").moveTo(*pts[0]).spline(pts[1:], includeCurrent=True).close().extrude(10)
result = cam.cut(cq.Workplane("XY").circle(5).extrude(10))
