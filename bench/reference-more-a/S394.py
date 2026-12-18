import cadquery as cq
import math

d = cq.Workplane("XY").circle(35).extrude(8).cut(cq.Workplane("XY").rect(30, 30).extrude(8))
result = d.faces(">Z").workplane().polarArray(26, 45, 360, 4).hole(6)
