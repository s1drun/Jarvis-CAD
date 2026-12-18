import cadquery as cq
import math

d = cq.Workplane("XY").circle(4).extrude(150)
core = cq.Workplane("XY").workplane(offset=149).circle(6).extrude(36)
r = d.union(core)
for i in range(6):
    r = r.union(cq.Workplane("XY").workplane(offset=150 + 2 + 7 * i).circle(12.5).extrude(3))
tip = cq.Workplane("XY").sphere(6).translate((0, 0, 185))
result = r.union(tip)
