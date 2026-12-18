import cadquery as cq
import math

foot = cq.Workplane("XY").circle(22.5).extrude(5)
stem = cq.Workplane("XY").workplane(offset=5).circle(10).extrude(25)
cup = cq.Workplane("XY").workplane(offset=30).circle(25).extrude(28)
r = foot.union(stem).union(cup)
result = r.cut(cq.Workplane("XY").sphere(21).translate((0, 0, 58)))
