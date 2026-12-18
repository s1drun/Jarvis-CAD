import cadquery as cq
import math

result = cq.Workplane("XY").circle(35).circle(30).extrude(5)
