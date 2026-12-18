import cadquery as cq
import math

plate = cq.Workplane("XY").box(40, 20, 3, centered=(True, True, False))
bridge = cq.Workplane("XY").box(14, 20, 17, centered=(True, True, False)).translate((0, 0, 3))
r = plate.union(bridge)
r = r.cut(cq.Workplane("XZ").center(0, 12).circle(5.25).extrude(15, both=True))
result = r.cut(cq.Workplane("XY").pushPoints([(-15, 0), (15, 0)]).circle(2).extrude(3))
