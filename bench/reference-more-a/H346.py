import cadquery as cq
import math

cap = cq.Workplane("XY").circle(19).extrude(20).cut(cq.Workplane("XY").circle(17).extrude(18))
ribs = cq.Workplane("XY").polarArray(19, 0, 360, 30).circle(0.75).extrude(20)
result = cap.union(ribs)
