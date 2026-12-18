import cadquery as cq
import math

result = cq.Workplane("XY").rect(60, 30).rect(56, 26).extrude(200)
