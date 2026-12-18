import cadquery as cq
import math

result = cq.Workplane("XY").polyline([(0, 0), (60, 0), (0, 60)]).close().extrude(5)
