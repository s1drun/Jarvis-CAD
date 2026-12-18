import cadquery as cq
import math

result = cq.Workplane("XY").circle(17.5).extrude(45).cut(cq.Workplane("YZ").center(0, 25).circle(10).extrude(20, both=True))
