import cadquery as cq
import math

disc = cq.Workplane("XY").circle(40).extrude(2)
rim = cq.Workplane("XY").workplane(offset=2).circle(40).circle(37).extrude(6)
r = disc.union(rim)
h = cq.Workplane("XY").circle(2).extrude(2)
h = h.union(cq.Workplane("XY").polarArray(12.5, 0, 360, 6).circle(2).extrude(2))
h = h.union(cq.Workplane("XY").polarArray(25, 0, 360, 12).circle(2).extrude(2))
result = r.cut(h)
