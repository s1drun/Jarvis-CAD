import cadquery as cq
import math

b = cq.Workplane("XY").box(50, 30, 25, centered=(True, True, False))
result = b.cut(cq.Workplane("XZ").polyline([(-8, 25), (8, 25), (0, 17)]).close().extrude(20, both=True))
