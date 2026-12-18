import cadquery as cq
import math

result = cq.Workplane("XY").box(120, 50, 4).faces(">Z").workplane().rarray(40, 30, 3, 2).hole(5)
