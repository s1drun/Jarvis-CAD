import cadquery as cq
import math

base = cq.Workplane("XY").box(15, 15, 6.5, centered=False)
lip = cq.Workplane("XY").box(12, 15, 2, centered=False).translate((15, 0, 4.5))
result = base.union(lip).cut(cq.Workplane("XY").center(7.5, 7.5).circle(2).extrude(6.5))
