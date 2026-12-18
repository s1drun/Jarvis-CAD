import cadquery as cq
import math

result = cq.Workplane("XY").rect(13, 13).circle(4).extrude(6.5)
