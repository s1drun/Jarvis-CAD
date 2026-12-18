import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(35, 0).lineTo(35, 80).threePointArc((35 - 10 + 10 * math.cos(math.pi / 4), 80 + 10 * math.sin(math.pi / 4)), (25, 90))
        .lineTo(28, 90).lineTo(28, 102).lineTo(26, 102).lineTo(26, 92).lineTo(25, 92)
        .threePointArc((25 + 8 * math.cos(math.pi / 4), 80 + 8 * math.sin(math.pi / 4)), (33, 80)).lineTo(33, 3).lineTo(0, 3).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
