import cadquery as cq
import math

wall = cq.Workplane("XY").box(6, 40, 120, centered=(False, True, False))
shelf = cq.Workplane("XY").box(120, 40, 6, centered=(False, True, False)).translate((0, 0, 114))
ring = cq.Workplane("XZ").center(103, 17).circle(100).circle(94).extrude(20, both=True)
quad = cq.Workplane("XY").box(103, 40, 100, centered=(False, True, False)).translate((0, 0, 17))
brace = ring.intersect(quad)
r = wall.union(shelf).union(brace)
r = r.cut(cq.Workplane("YZ").pushPoints([(0, 30), (0, 80)]).circle(2.5).extrude(6))
result = r.cut(cq.Workplane("XY").pushPoints([(40, 0), (95, 0)]).circle(2.5).extrude(6).translate((0, 0, 114)))
