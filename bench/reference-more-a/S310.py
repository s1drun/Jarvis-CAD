import cadquery as cq
import math

result = cq.Workplane("XY").rect(150, 100).rect(120, 70).extrude(8)
