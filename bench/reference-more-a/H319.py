import cadquery as cq
import math

bowl = cq.Workplane("XY").sphere(40).cut(cq.Workplane("XY").sphere(37.5))
bowl = bowl.cut(cq.Workplane("XY").box(100, 100, 50, centered=(True, True, False)))
h = cq.Workplane("XY").box(250, 20, 4, centered=(False, True, True))
h = h.cut(cq.Workplane("XY").center(240, 0).circle(4).extrude(5, both=True))
h = h.rotate((0, 0, 0), (0, 1, 0), -60).translate((37, 0, -2))
result = bowl.union(h)
