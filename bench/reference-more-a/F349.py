import cadquery as cq
import math

b = cq.Workplane("XY").box(60, 30, 2, centered=(True, True, False))
rails = (cq.Workplane("XY").box(60, 4, 3, centered=(True, False, False)).translate((0, -15, 2))
         .union(cq.Workplane("XY").box(4, 30, 3, centered=(False, True, False)).translate((26, 0, 2)))
         .union(cq.Workplane("XY").box(4, 30, 3, centered=(False, True, False)).translate((-30, 0, 2))))
lips = (cq.Workplane("XY").box(60, 5.5, 1, centered=(True, False, False)).translate((0, -15, 4))
        .union(cq.Workplane("XY").box(5.5, 30, 1, centered=(False, True, False)).translate((24.5, 0, 4)))
        .union(cq.Workplane("XY").box(5.5, 30, 1, centered=(False, True, False)).translate((-30, 0, 4))))
r = b.union(rails).union(lips)
result = r.cut(cq.Workplane("XY").pushPoints([(-23, 0), (23, 0)]).circle(1.5).extrude(2))
