import cadquery as cq
import math

r = 30 / (2 * math.sin(math.pi / 5))
result = cq.Workplane("XY").polygon(5, 2 * r).extrude(20)
