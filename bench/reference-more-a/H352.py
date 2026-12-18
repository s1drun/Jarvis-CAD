import cadquery as cq
import math

pts = []
for i in range(10):
    r = 40 if i % 2 == 0 else 17.5
    a = math.pi / 2 + math.pi * i / 5
    pts.append((r * math.cos(a), r * math.sin(a)))
star = cq.Workplane("XY").polyline(pts).close()
wall = star.offset2D(1, "intersection").extrude(15).cut(cq.Workplane("XY").polyline(pts).close().extrude(15))
lip = cq.Workplane("XY").workplane(offset=13).polyline(pts).close().offset2D(5, "intersection").extrude(2)
lip = lip.cut(cq.Workplane("XY").polyline(pts).close().extrude(15))
result = wall.union(lip)
