import cadquery as cq
import math

r = cq.Workplane("XY").circle(25).circle(15).extrude(5)
ears = cq.Workplane("XY").polarArray(30, 90, 360, 3).circle(7).extrude(5)
r = r.union(ears)
result = r.cut(cq.Workplane("XY").polarArray(30, 90, 360, 3).circle(2.5).extrude(5))
