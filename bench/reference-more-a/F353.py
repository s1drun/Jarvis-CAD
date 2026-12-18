import cadquery as cq
import math

stock = cq.Workplane("XY").box(20, 60, 12, centered=False)
blade = cq.Workplane("XY").box(100, 20, 3, centered=False).translate((0, 0, 4.5))
result = stock.union(blade)
