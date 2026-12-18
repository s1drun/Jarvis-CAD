import cadquery as cq
import math

plate = cq.Workplane("XY").box(50, 18, 3, centered=(True, True, False))
block = cq.Workplane("XY").box(12, 18, 10, centered=(True, True, False)).translate((0, 0, 3))
r = plate.union(block).cut(cq.Workplane("XY").box(5, 20, 6, centered=(True, True, False)).translate((0, 0, 7)))
for x in (-18, 18):
    r = r.cut(cq.Workplane("XY").center(x, 0).circle(2).extrude(3))
    r = r.cut(cq.Workplane("XY").add(cq.Solid.makeCone(2, 4, 2, cq.Vector(x, 0, 1))))
result = r
