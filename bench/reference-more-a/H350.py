import cadquery as cq
import math

plate = cq.Workplane("XZ").circle(22.5).extrude(-6)
plate = plate.cut(cq.Workplane("XZ").pushPoints([(-12.5, 0), (12.5, 0)]).circle(2).extrude(-6))
path = cq.Workplane("YZ").moveTo(5, 0).threePointArc((5 + 40 * math.sin(math.pi / 4), 40 - 40 * math.cos(math.pi / 4)), (45, 40))
prof = cq.Workplane(cq.Plane(origin=(0, 5, 0), xDir=(1, 0, 0), normal=(0, 1, 0))).circle(5)
arm = prof.sweep(path)
ball = cq.Workplane("XY").sphere(9).translate((0, 45, 40))
result = plate.union(arm).union(ball)
