import cadquery as cq
import math
result = cq.Workplane("XY").polygon(8, 50 / math.cos(math.pi / 8)).extrude(10).rotate((0, 0, 0), (0, 0, 1), 22.5)
