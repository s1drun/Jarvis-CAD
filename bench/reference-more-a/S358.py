import cadquery as cq
import math

tri = cq.Workplane("XY").polygon(3, 50 / math.cos(math.radians(30))).extrude(5)
result = cq.Workplane("XY").box(100, 100, 5, centered=(True, True, False)).cut(tri)
