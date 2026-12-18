import cadquery as cq
import math

pts = []
for i in range(16):
    r = 45 if i % 2 == 0 else 30
    a = math.pi * i / 8
    pts.append((r * math.cos(a), r * math.sin(a)))
s = cq.Workplane("XY").polyline(pts).close().twistExtrude(150, 45)
result = s.cut(cq.Workplane("XY").workplane(offset=10).circle(20).extrude(140))
