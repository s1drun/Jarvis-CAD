import cadquery as cq
import math

top = cq.Workplane("XY").box(60, 50, 5, centered=(True, False, False)).translate((0, 0, 55))
wall = cq.Workplane("XY").box(60, 5, 60, centered=(True, False, False))
arm = cq.Workplane("XY").box(60, 50, 5, centered=(True, False, False))
lip = cq.Workplane("XY").box(60, 5, 15, centered=(True, False, False)).translate((0, 45, 0))
r = top.union(wall).union(arm).union(lip)
result = r.cut(cq.Workplane("XY").pushPoints([(-20, 30), (0, 30), (20, 30)]).circle(2.25).extrude(5).translate((0, 0, 55)))
