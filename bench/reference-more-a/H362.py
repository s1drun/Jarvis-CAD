import cadquery as cq
import math

base = cq.Workplane("XY").circle(25).extrude(10)
path = cq.Workplane("XZ").moveTo(0, 10).lineTo(0, 160).threePointArc((60, 220), (120, 160))
prof = cq.Workplane("XY").workplane(offset=10).circle(11).circle(8)
tube = prof.sweep(path)
r = base.union(tube)
result = r.cut(cq.Workplane("XY").circle(8).extrude(11))
