import cadquery as cq
import math

prof = (cq.Workplane("XY").moveTo(10, 0).threePointArc((0, 10), (-10, 0)).lineTo(-3, 0).threePointArc((-7.0, -3.0), (-3.0, -7.0))
        .lineTo(0, -3).lineTo(0, 0).close())
prof = cq.Workplane("XY").circle(10)
flute1 = cq.Workplane("XY").center(5.5, 5.5).circle(4.5)
s = (cq.Workplane("XY").circle(10).extrude(1))
w = cq.Workplane("XY").circle(10).extrude(150)
pts = []
for i in range(73):
    a = math.radians(5 * i)
    r = 10 if (i % 36) < 24 else 6.5
    pts.append((r * math.cos(a), r * math.sin(a)))
blade = cq.Workplane("XY").polyline(pts[:-1]).close().twistExtrude(120, 720)
shank = cq.Workplane("XY").workplane(offset=119).circle(10).extrude(31)
result = blade.union(shank)
