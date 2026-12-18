import cadquery as cq
import math

result = cq.Workplane("XY").box(90, 40, 6).faces(">Z").workplane().pushPoints([(-30, 0), (0, 0), (30, 0)]).cskHole(5, 10, 90)
