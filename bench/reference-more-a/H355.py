import cadquery as cq
import math

b = cq.Workplane("XY").sphere(60).cut(cq.Workplane("XY").sphere(58))
b = b.cut(cq.Workplane("XY").box(140, 140, 70, centered=(True, True, False)))
rim = cq.Workplane("XY").workplane(offset=-2).circle(68).circle(59).extrude(2)
b = b.union(rim)
holes = cq.Workplane("XY").circle(2).extrude(-70)
for ang, n in ((30, 8), (50, 12), (70, 16)):
    one = cq.Workplane("XY").circle(2).extrude(-70).rotate((0, 0, 0), (0, 1, 0), ang)
    for k in range(n):
        holes = holes.union(one.rotate((0, 0, 0), (0, 0, 1), 360 * k / n))
result = b.cut(holes)
