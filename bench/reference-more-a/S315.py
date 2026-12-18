import cadquery as cq
import math

result = cq.Workplane("XZ").polyline([(0, 0), (80, 0), (80, 6), (0, 0.5)]).close().extrude(12.5, both=True)
