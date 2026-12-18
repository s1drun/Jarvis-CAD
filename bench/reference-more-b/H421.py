import cadquery as cq
import math
a = math.radians(20)
k = 5 * math.tan(a / 2)
xt = 270 - 5 * math.sin(a) + k * math.cos(a)
xb = 270 + 5 * math.sin(a) - k * math.cos(a)
L = 160
end_t = (270 - 5 * math.sin(a) + L * math.cos(a), 5 * math.cos(a) + L * math.sin(a))
end_b = (270 + 5 * math.sin(a) + L * math.cos(a), -5 * math.cos(a) + L * math.sin(a))
pts = [(-end_b[0], end_b[1]), (-xb, -5), (xb, -5), end_b, end_t, (xt, 5), (-xt, 5), (-end_t[0], end_t[1])]
side = cq.Workplane("XZ").polyline(pts).close().extrude(110, both=True)
plan = cq.Workplane("XY").slot2D(800, 210).extrude(100, both=True)
result = side.intersect(plan)
