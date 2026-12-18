import cadquery as cq
import math
pts = []
for i in range(10):
    r = 30 if i % 2 == 0 else 12
    a = math.radians(90 + 36 * i)
    pts.append((r * math.cos(a), r * math.sin(a)))
result = cq.Workplane("XY").polyline(pts).close().extrude(5)
