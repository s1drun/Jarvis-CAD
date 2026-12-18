import cadquery as cq
import math

result = cq.Workplane("XY").box(100, 80, 3).cut(cq.Workplane("XY").rarray(15, 1, 6, 1).rect(10, 10).extrude(3, both=True))
