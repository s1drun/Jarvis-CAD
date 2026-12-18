import cadquery as cq
import math

result = cq.Workplane("XY").circle(20).extrude(300).edges().chamfer(2)
