import cadquery as cq
import math

result = cq.Workplane("XY").box(50, 30, 1.5).faces(">Z").workplane().pushPoints([(-15, 0), (15, 0)]).hole(6.5)
