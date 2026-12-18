import cadquery as cq
import math
th = math.acos(15 / 35)
tp = (15 * math.sin(th), 15 + 15 * math.cos(th))  # where the straight flank meets the round end
prof = cq.Workplane("XZ").moveTo(0, 0).threePointArc((15, 15), tp).lineTo(0, 50).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
