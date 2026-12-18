import cadquery as cq
import math

r = cq.Workplane("XY").circle(26).extrude(8).edges(">Z").fillet(3)
r = r.cut(cq.Workplane("XY").rect(8, 8).extrude(8)).cut(cq.Workplane("XY").circle(9).extrude(2))
result = r.cut(cq.Workplane("XY").pushPoints([(-19, 0), (19, 0)]).circle(1.75).extrude(8))
