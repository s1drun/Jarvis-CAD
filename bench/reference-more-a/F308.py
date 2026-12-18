import cadquery as cq
import math

b = cq.Workplane("XY").circle(15).workplane(offset=35).circle(12.5).loft()
result = b.faces(">Z").workplane().cskHole(4, 8, 90)
