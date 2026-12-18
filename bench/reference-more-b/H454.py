import cadquery as cq
import math
d = math.hypot(60, 40)
R = (d * d + 15 * 15) / 30
body = cq.Workplane("XY").box(120, 80, 20, centered=(True, True, False)).intersect(cq.Workplane("XY").sphere(R).translate((0, 0, 20 - R)))
result = body.faces("<Z").shell(-2)
