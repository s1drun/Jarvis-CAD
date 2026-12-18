import cadquery as cq
import math

o = [(-30, 0), (-13, 0), (-13, 18), (13, 18), (13, 0), (30, 0), (30, 2), (15, 2), (15, 20), (-15, 20), (-15, 2), (-30, 2)]
result = cq.Workplane("XY").polyline(o).close().extrude(100)
