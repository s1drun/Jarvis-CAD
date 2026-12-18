import cadquery as cq
import math
r = cq.Workplane("XY").circle(12.5).extrude(8)
grooves = cq.Workplane("XY").polarArray(12.5, 9, 360, 20).circle(1).extrude(8)
r = r.cut(grooves)
r = r.cut(cq.Workplane("XY").circle(1.6).extrude(8))
r = r.cut(cq.Workplane("XY").polygon(6, 5.5 / math.cos(math.radians(30))).extrude(2.5))
result = r
