import cadquery as cq
import math
pts = []
for i in range(10):
    r = 25 if i % 2 == 0 else 10
    a = math.radians(90 + i * 36)
    pts.append((r * math.cos(a), r * math.sin(a)))
result = cq.Workplane("XY").polyline(pts).close().twistExtrude(100, 72)
