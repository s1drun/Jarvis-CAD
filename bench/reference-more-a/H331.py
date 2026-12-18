import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(10, 0).lineTo(15, 15).lineTo(15, 85)
        .threePointArc((15 * math.cos(math.pi / 4), 85 + 15 * math.sin(math.pi / 4)), (0, 100)).close())
h = prof.revolve(360, (0, 0, 0), (0, 1, 0))
for i in range(6):
    a = math.radians(60 * i)
    h = h.cut(cq.Workplane("XY").workplane(offset=20).center(16 * math.cos(a), 16 * math.sin(a)).circle(3).extrude(60))
result = h.cut(cq.Workplane("XY").polygon(6, 6 / math.cos(math.radians(30))).extrude(30))
