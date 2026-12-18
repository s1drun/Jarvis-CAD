import cadquery as cq
import math

R0 = (55 ** 2 + 15 ** 2) / (2 * 15)
dome = cq.Workplane("XY").sphere(R0).translate((0, 0, 15 - R0)).intersect(cq.Workplane("XY").box(120, 120, 20, centered=(True, True, False)))
dome = dome.cut(cq.Workplane("XY").sphere(R0 - 3).translate((0, 0, 15 - R0)))
for i in range(12):
    dome = dome.cut(cq.Workplane("XY").center(27, 0).rect(30, 4).extrude(20).rotate((0, 0, 0), (0, 0, 1), 30 * i))
result = dome
