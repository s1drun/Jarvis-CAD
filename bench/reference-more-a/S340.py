import cadquery as cq
import math

result = cq.Workplane("XY").rect(50, 50).workplane(offset=35).rect(20, 20).loft()
