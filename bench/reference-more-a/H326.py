import cadquery as cq
import math

core = cq.Workplane("XY").circle(4).extrude(64)
helix = cq.Wire.makeHelix(4, 56, 3.9)
tri = cq.Workplane("XZ").polyline([(3.9, -1.6), (6, 0), (3.9, 1.6)]).close()
thread = tri.sweep(cq.Workplane("XY").add(helix), isFrenet=True).translate((0, 0, 2))
head = cq.Workplane("XY").workplane(offset=60).circle(8).extrude(4)
result = core.union(thread).union(head)
