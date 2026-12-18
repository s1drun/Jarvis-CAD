import cadquery as cq
import math

result = cq.Workplane("XY").circle(12.5).workplane(offset=300).rect(40, 40).loft()
