import cadquery as cq
import math

b = cq.Workplane("XY").box(60, 20, 25, centered=(True, True, False))
b = b.cut(cq.Workplane("XZ").pushPoints([(-17.5, 12.5), (17.5, 12.5)]).circle(7.75).extrude(10, both=True))
result = b.cut(cq.Workplane("XY").circle(2.5).extrude(25))
