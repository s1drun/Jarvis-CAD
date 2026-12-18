import cadquery as cq
import math

d, r1, r2 = 120.0, 12.0, 8.0
a = math.asin((r1 - r2) / d)
n = (math.sin(a), math.cos(a))
pts = [(r1 * n[0], r1 * n[1]), (d + r2 * n[0], r2 * n[1]), (d + r2 * n[0], -r2 * n[1]), (r1 * n[0], -r1 * n[1])]
body = cq.Workplane("XY").polyline(pts).close().extrude(8)
body = body.union(cq.Workplane("XY").circle(r1).extrude(8)).union(cq.Workplane("XY").center(d, 0).circle(r2).extrude(8))
result = body.cut(cq.Workplane("XY").circle(5).extrude(8)).cut(cq.Workplane("XY").center(d, 0).circle(3).extrude(8))
