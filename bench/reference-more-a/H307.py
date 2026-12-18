import cadquery as cq
import math

path = cq.Workplane("XZ").moveTo(-50, 80).lineTo(-50, 0).threePointArc((0, -50), (50, 0)).lineTo(50, 80)
prof = cq.Workplane(cq.Plane(origin=(-50, 0, 80), xDir=(1, 0, 0), normal=(0, 0, -1))).circle(20).circle(17)
result = prof.sweep(path)
