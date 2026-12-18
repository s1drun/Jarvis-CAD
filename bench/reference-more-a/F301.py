import cadquery as cq
import math

b = cq.Workplane("XY").box(90, 30, 25, centered=(True, True, False))
pts = [(-25, 0), (0, 0), (25, 0)]
b = b.cut(cq.Workplane("XY").workplane(offset=5).pushPoints(pts).circle(7).extrude(20))
result = b.cut(cq.Workplane("XY").pushPoints(pts).circle(2).extrude(6))
