import cadquery as cq
import math

base = cq.Workplane("XY").box(150, 62, 6, centered=(True, True, False))
wall = (cq.Workplane("XZ").moveTo(-75, 0).lineTo(-75, 70).spline([(-40, 90), (0, 100), (40, 90), (75, 70)], includeCurrent=True)
        .lineTo(75, 0).close().extrude(3, both=True))
result = base.union(wall.translate((0, 28, 0))).union(wall.translate((0, -28, 0)))
