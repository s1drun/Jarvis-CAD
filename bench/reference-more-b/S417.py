import cadquery as cq
import math
r = cq.Workplane("XY").polygon(8, 30 / math.cos(math.pi / 8)).extrude(50).rotate((0, 0, 0), (0, 0, 1), 22.5)
result = r.faces(">Z").workplane().hole(10)
