import cadquery as cq
import math

lid = cq.Workplane("XY").circle(24.5).extrude(12)
lid = lid.cut(cq.Workplane("XY").circle(22.5).extrude(10))
h = cq.Workplane("XY").workplane(offset=10).circle(1.5).extrude(2)
h = h.union(cq.Workplane("XY").workplane(offset=10).polarArray(10, 0, 360, 6).circle(1.5).extrude(2))
result = lid.cut(h)
