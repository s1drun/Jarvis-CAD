import cadquery as cq
import math

result = cq.Workplane("XY").circle(25).extrude(10).cut(cq.Workplane("XY").center(10, 0).circle(6).extrude(10))
