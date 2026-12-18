import cadquery as cq
import math

p = cq.Workplane("XY").box(45, 30, 5, centered=(False, True, False)).union(cq.Workplane("XY").center(45, 0).circle(15).extrude(5))
result = p.cut(cq.Workplane("XY").center(45, 0).circle(5).extrude(5))
