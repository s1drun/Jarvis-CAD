import cadquery as cq
import math

c = cq.Workplane("XY").circle(15).extrude(60).faces(">Z").workplane().hole(10, 40)
result = c.cut(cq.Workplane("XZ").center(0, 40).circle(2.5).extrude(20, both=True))
