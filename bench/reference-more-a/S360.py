import cadquery as cq
import math

b = cq.Workplane("XY").box(100, 50, 30).edges("|Z").chamfer(4)
result = b.cut(cq.Workplane("YZ").circle(10).extrude(60, both=True))
