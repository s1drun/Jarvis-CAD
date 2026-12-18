import cadquery as cq
import math

b = cq.Workplane("XY").box(60, 50, 40, centered=(True, True, False))
b = b.cut(cq.Workplane("YZ").polyline([(-15, 40), (15, 40), (0, 25)]).close().extrude(35, both=True))
b = b.cut(cq.Workplane("XY").box(70, 3, 4.5, centered=(True, True, False)).translate((0, 0, 21)))
for y in (-25, 25):
    b = b.cut(cq.Workplane("XY").box(70, 16, 6, centered=(True, True, False)).translate((0, y, 10)))
result = b
