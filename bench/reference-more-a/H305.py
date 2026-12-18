import cadquery as cq
import math

path = cq.Workplane("XZ").moveTo(-95, 0).lineTo(-80, 0).threePointArc((0, 80), (80, 0)).lineTo(95, 0)
prof = cq.Workplane(cq.Plane(origin=(-95, 0, 0), xDir=(0, 1, 0), normal=(1, 0, 0))).circle(3)
result = prof.sweep(path, transition="round")
