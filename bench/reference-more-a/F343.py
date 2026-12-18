import cadquery as cq
import math

base = cq.Workplane("XY").box(110, 65, 20, centered=(True, True, False))
h = cq.Workplane("XY").box(80, 25, 25, centered=(True, True, False)).edges(">Z").fillet(8).translate((0, 0, 20))
result = base.union(h)
