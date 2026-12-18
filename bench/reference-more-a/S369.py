import cadquery as cq
import math

result = cq.Workplane("XY").box(150, 100, 3).cut(cq.Workplane("XY").rarray(1, 15, 1, 5).slot2D(80, 8).extrude(3, both=True))
