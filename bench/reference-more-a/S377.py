import cadquery as cq
import math

result = cq.Workplane("XY").rect(12, 12).extrude(100).union(cq.Workplane("XY").circle(4).extrude(-15)).union(
    cq.Workplane("XY").workplane(offset=100).circle(4).extrude(15))
