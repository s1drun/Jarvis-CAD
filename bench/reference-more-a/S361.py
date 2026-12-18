import cadquery as cq
import math

h = cq.Workplane("XY").polygon(6, 80).extrude(6)
result = h.faces(">Z").workplane().polarArray(30, 0, 360, 6).hole(5)
