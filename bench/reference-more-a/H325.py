import cadquery as cq
import math

pole = cq.Workplane("XY").circle(10).extrude(200)
for i in range(12):
    step = cq.Workplane("XY").box(60, 25, 5, centered=(False, True, False)).translate((0, 0, 15 * i)).rotate((0, 0, 0), (0, 0, 1), 30 * i)
    pole = pole.union(step)
result = pole
