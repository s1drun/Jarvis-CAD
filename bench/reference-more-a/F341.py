import cadquery as cq
import math

b = cq.Workplane("XY").circle(11).extrude(6)
b = b.union(cq.Workplane("XY").center(25, 0).rect(50, 14).extrude(6)).union(cq.Workplane("XY").center(50, 0).circle(7).extrude(6))
b = b.union(cq.Workplane("XY").center(0, 17.5).rect(14, 35).extrude(6)).union(cq.Workplane("XY").center(0, 35).circle(7).extrude(6))
b = b.cut(cq.Workplane("XY").circle(4).extrude(6))
result = b.cut(cq.Workplane("XY").pushPoints([(50, 0), (0, 35)]).circle(2.5).extrude(6))
