import cadquery as cq
import math

result = cq.Workplane("XY").circle(20).extrude(3).faces(">Z").workplane().cskHole(5, 10, 90)
