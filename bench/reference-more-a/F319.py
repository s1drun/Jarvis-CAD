import cadquery as cq
import math

blk = cq.Workplane("XY").box(60, 30, 25, centered=(True, False, False))
fence = cq.Workplane("XY").box(60, 5, 35, centered=(True, False, False)).translate((0, -5, -10))
r = blk.union(fence)
result = r.cut(cq.Workplane("XY").pushPoints([(-16, 9), (16, 9)]).circle(4.1).extrude(25))
