import cadquery as cq
import math

result = cq.Workplane("XY").box(100, 100, 6).edges("|Z").fillet(10).faces(">Z").workplane().hole(50)
