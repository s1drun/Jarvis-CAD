import cadquery as cq
import math

prof = cq.Workplane("XZ").polyline([(0, 0), (42.5, 0), (58.5, 98), (66, 98), (66, 110), (57.5, 110), (40, 4), (0, 4)]).close()
p = prof.revolve(360, (0, 0, 0), (0, 1, 0))
h = cq.Workplane("XY").circle(4).extrude(4).union(cq.Workplane("XY").polarArray(25, 0, 360, 4).circle(4).extrude(4))
result = p.cut(h)
