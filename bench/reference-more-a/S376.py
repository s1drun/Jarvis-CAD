import cadquery as cq
import math

R0 = 80 / math.sqrt(3)
t = cq.Workplane("XY").polygon(3, 2 * R0).extrude(6)
result = t.faces(">Z").workplane().polarArray(R0 - 15, 0, 360, 3).hole(8)
