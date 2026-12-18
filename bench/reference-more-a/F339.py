import cadquery as cq
import math

b = cq.Workplane("XY").box(150, 25, 6, centered=False)
b = b.cut(cq.Workplane("XY").center(12, 12.5).circle(4).extrude(6))
result = b.cut(cq.Workplane("XY").box(10, 12, 6, centered=False).translate((120, 0, 0)))
