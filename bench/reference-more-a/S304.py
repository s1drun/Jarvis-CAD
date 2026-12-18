import cadquery as cq
import math

result = cq.Workplane("XY").polyline([(0, 0), (30, 0), (30, 3), (3, 3), (3, 30), (0, 30)]).close().extrude(100)
