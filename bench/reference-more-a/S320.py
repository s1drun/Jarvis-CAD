import cadquery as cq
import math

result = cq.Workplane("XY").sphere(6).intersect(cq.Workplane("XY").box(14, 14, 7, centered=(True, True, False))).union(
    cq.Workplane("XY").circle(3).extrude(-20))
