import cadquery as cq
import math

result = cq.Workplane("XY").slot2D(90, 40).extrude(4)
