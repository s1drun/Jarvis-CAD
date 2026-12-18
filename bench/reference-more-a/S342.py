import cadquery as cq
import math

o = [(-20.5, 0), (20.5, 0), (20.5, 41), (11.5, 41), (11.5, 38.5), (18, 38.5), (18, 2.5), (-18, 2.5), (-18, 38.5), (-11.5, 38.5), (-11.5, 41), (-20.5, 41)]
result = cq.Workplane("XY").polyline(o).close().extrude(100)
