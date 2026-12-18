import cadquery as cq
import math

result = cq.Workplane("XY").box(100, 60, 5).cut(cq.Workplane("XY").box(40, 30, 5).translate((0, 15, 0)))
