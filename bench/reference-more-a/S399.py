import cadquery as cq
import math

result = cq.Workplane("XY").box(120, 80, 60).cut(cq.Workplane("XY").box(114, 74, 54))
