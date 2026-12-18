import cadquery as cq
import math

R0 = (50 ** 2 + 15 ** 2) / (2 * 15)
dome = cq.Workplane("XY").sphere(R0).translate((0, 0, 15 - R0)).intersect(cq.Workplane("XY").box(110, 110, 20, centered=(True, True, False)))
dome = dome.cut(cq.Workplane("XY").sphere(R0 - 3).translate((0, 0, 15 - R0)))
lip = cq.Workplane("XY").workplane(offset=-8).circle(45).circle(42).extrude(8.5)
knob = cq.Workplane("XY").sphere(10).translate((0, 0, 22))
result = dome.union(lip).union(knob)
