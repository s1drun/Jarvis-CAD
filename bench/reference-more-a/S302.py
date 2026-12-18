import cadquery as cq
import math

result = cq.Workplane("XY").circle(7.5).circle(5.25).extrude(40)
