import cadquery as cq
import math

outer = cq.Workplane("XY").ellipse(130, 80).workplane(offset=35).ellipse(150, 100).loft()
result = outer.faces(">Z").shell(-3)
