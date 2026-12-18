import cadquery as cq
import math

plate = cq.Workplane("XY").box(50, 4, 20, centered=(True, False, False))
ring = cq.Workplane("XY").center(0, 18.5).circle(16.5).circle(12.5).extrude(20)
r = plate.union(ring)
r = r.cut(cq.Workplane("XY").box(18, 20, 20, centered=(True, False, False)).translate((0, 25, 0)))
result = r.cut(cq.Workplane("XZ").pushPoints([(-20, 10), (20, 10)]).circle(2).extrude(-4))
