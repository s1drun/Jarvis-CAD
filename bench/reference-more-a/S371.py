import cadquery as cq
import math

f = cq.Workplane("XY").rect(80, 120).rect(64, 104).extrude(10)
result = f.union(cq.Workplane("XY").rect(8, 110).extrude(10)).union(cq.Workplane("XY").rect(70, 8).extrude(10))
