import cadquery as cq
import math

Rs = (12 ** 2 + 4 ** 2) / (2 * 4)
w = cq.Workplane("XY").circle(12).extrude(6).intersect(cq.Workplane("XY").sphere(Rs).translate((0, 0, 6 - Rs)).union(
    cq.Workplane("XY").circle(12).extrude(2)))
result = w.cut(cq.Workplane("XY").circle(4.25).extrude(6))
