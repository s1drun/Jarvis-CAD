import cadquery as cq
import math

result = cq.Workplane("XY").polygon(6, 22 / math.cos(math.radians(30))).extrude(150)
