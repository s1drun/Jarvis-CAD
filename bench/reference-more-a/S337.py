import cadquery as cq
import math

result = cq.Workplane("XY").box(70, 50, 25).edges("|Z").fillet(6).faces(">Z").workplane().hole(20)
