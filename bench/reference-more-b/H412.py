import cadquery as cq
import math
outer = cq.Workplane("XY").polygon(6, 80).twistExtrude(200, 60)
d_in = 2 * (40 * math.cos(math.radians(30)) - 2) / math.cos(math.radians(30))
inner = cq.Workplane("XY").polygon(6, d_in).twistExtrude(200, 60)
inner = inner.intersect(cq.Workplane("XY").workplane(offset=3).rect(100, 100).extrude(200))
result = outer.cut(inner)
