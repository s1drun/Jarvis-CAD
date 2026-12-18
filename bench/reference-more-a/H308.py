import cadquery as cq
import math

a = math.radians(45)
cx, cz = 200, -40
ex, ez = cx + 40 * math.sin(a), cz + 40 * math.cos(a)
mx, mz = cx + 40 * math.sin(a / 2), cz + 40 * math.cos(a / 2)
fx, fz = ex + 60 * math.cos(a), ez - 60 * math.sin(a)
path = cq.Workplane("XZ").moveTo(0, 0).lineTo(200, 0).threePointArc((mx, mz), (ex, ez)).lineTo(fx, fz)
prof = cq.Workplane("YZ").circle(10).circle(7.5)
result = prof.sweep(path)
