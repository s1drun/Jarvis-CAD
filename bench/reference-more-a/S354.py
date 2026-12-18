import cadquery as cq
import math

result = cq.Workplane("XY").ellipse(30, 15).extrude(80).cut(cq.Workplane("XY").ellipse(27.5, 12.5).extrude(80))
