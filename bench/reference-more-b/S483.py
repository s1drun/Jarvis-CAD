import cadquery as cq
import math
R = 100 / math.sqrt(3)
r_in = R - 2 * 10
result = cq.Workplane("XY").polygon(3, 2 * R).extrude(4).cut(cq.Workplane("XY").polygon(3, 2 * r_in).extrude(4))
