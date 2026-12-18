import cadquery as cq
import math

result = cq.Workplane("XY").rect(15, 15).extrude(90).edges("|Z").fillet(3)
