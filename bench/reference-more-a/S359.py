import cadquery as cq
import math

result = cq.Workplane("XY").box(90, 90, 4).faces(">Z").workplane().polarArray(35, 0, 360, 8).hole(6)
