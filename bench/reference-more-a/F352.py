import cadquery as cq
import math

s = cq.Workplane("XY").rect(270, 60).extrude(6).translate((135, 0, 0)).union(cq.Workplane("XY").circle(30).extrude(6))
s = s.cut(cq.Workplane("XY").circle(15).extrude(6))
result = s.cut(cq.Workplane("XY").pushPoints([(30 + 10 * i, 0) for i in range(23)]).circle(1.5).extrude(6))
