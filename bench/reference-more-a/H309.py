import cadquery as cq
import math

hub = cq.Workplane("XZ").circle(11).extrude(-40)
hub = hub.cut(cq.Workplane("XZ").rect(8, 8).extrude(-15))
path = cq.Workplane("XY").moveTo(0, 34).lineTo(95, 34).threePointArc((95 + 20 * math.sin(math.pi / 4), 14 + 20 * math.cos(math.pi / 4)), (115, 14))
prof = cq.Workplane(cq.Plane(origin=(0, 34, 0), xDir=(0, 1, 0), normal=(1, 0, 0))).ellipse(6, 10)
lever = prof.sweep(path)
result = hub.union(lever)
