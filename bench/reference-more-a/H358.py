import cadquery as cq
import math

k = cq.Workplane("XY").workplane(offset=8).circle(15).extrude(18)
k = k.union(cq.Workplane("XY").workplane(offset=8).polarArray(18, 90, 360, 5).circle(7).extrude(18))
k = k.faces(">Z").edges().fillet(2)
k = k.union(cq.Workplane("XY").circle(10).extrude(8.5))
k = k.cut(cq.Workplane("XY").circle(4.25).extrude(26))
result = k.cut(cq.Workplane("XY").polygon(6, 13 / math.cos(math.radians(30))).extrude(6.5))
