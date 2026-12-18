import cadquery as cq
import math

cup = cq.Workplane("XY").circle(25).extrude(40)
handle = cq.Workplane("XY").box(105, 15, 4, centered=(False, True, False)).translate((0, 0, 36))
r = cup.union(handle)
result = r.cut(cq.Workplane("XY").workplane(offset=2).circle(23).extrude(40))
