import cadquery as cq
import math

result = cq.Workplane("XY").box(200, 150, 12).edges("|Z").chamfer(20)
