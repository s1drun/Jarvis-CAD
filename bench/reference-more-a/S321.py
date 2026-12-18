import cadquery as cq
import math

p = cq.Workplane("XY").circle(6).extrude(3).union(cq.Workplane("XY").circle(4).extrude(43))
result = p.cut(cq.Workplane("XZ").center(0, 39).circle(1).extrude(5, both=True))
