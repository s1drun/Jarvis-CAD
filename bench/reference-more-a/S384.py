import cadquery as cq
import math

b = cq.Workplane("XY").box(250, 30, 10)
result = b.faces(">Z").workplane().rarray(25, 1, 10, 1).hole(6)
