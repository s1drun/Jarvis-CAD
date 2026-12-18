import cadquery as cq
import math

r1, r2, r3 = 13.5, 10, 7
path = (cq.Workplane("XY").moveTo(-18, -r3).lineTo(45, -r3)
        .threePointArc((45 + r3, 0), (45, r3)).lineTo(-15, r3)
        .threePointArc((-15 - r2, r3 - r2), (-15, r3 - 2 * r2)).lineTo(55, r3 - 2 * r2)
        .threePointArc((55 + r1, r3 - 2 * r2 + r1), (55, r3 - 2 * r2 + 2 * r1)).lineTo(-10, r3 - 2 * r2 + 2 * r1))
prof = cq.Workplane(cq.Plane(origin=(-18, -r3, 0), xDir=(0, 1, 0), normal=(1, 0, 0))).circle(1.5)
result = prof.sweep(path, transition="round")
