import cadquery as cq
import math

b = cq.Workplane("XY").box(50, 50, 20).faces(">Z").workplane().hole(30)
result = b.cut(cq.Workplane("YZ").circle(4).extrude(26))
