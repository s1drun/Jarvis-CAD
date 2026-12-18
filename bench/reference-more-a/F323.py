import cadquery as cq
import math

plate = cq.Workplane("XY").circle(25).extrude(4)
cup = cq.Workplane("XY").workplane(offset=4).circle(15.5).circle(12.75).extrude(15)
r = plate.union(cup)
result = r.cut(cq.Workplane("XY").polarArray(19, 90, 360, 3).circle(2).extrude(4))
