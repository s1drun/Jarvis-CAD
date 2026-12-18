import cadquery as cq
import math

c = cq.Workplane("XY").circle(12).circle(6).extrude(10)
result = c.cut(cq.Workplane("YZ").center(0, 5).circle(1.65).extrude(13))
