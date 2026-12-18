import cadquery as cq
import math

b = cq.Workplane("XZ").rect(80, 50).extrude(10, both=True).translate((0, 0, 25))
o = cq.Workplane("XZ").center(0, 5).rect(40, 10).extrude(15, both=True).union(cq.Workplane("XZ").center(0, 10).circle(20).extrude(15, both=True))
result = b.cut(o)
