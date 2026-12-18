import cadquery as cq
import math

result = cq.Workplane("XY").rect(20, 100).extrude(8).translate((-30, 0, 0)).union(
    cq.Workplane("XY").rect(20, 100).extrude(8).translate((30, 0, 0))).union(cq.Workplane("XY").rect(60, 20).extrude(8))
