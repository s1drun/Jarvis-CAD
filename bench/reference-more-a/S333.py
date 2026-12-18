import cadquery as cq
import math

result = cq.Workplane("XZ").polyline([(0, 0), (60, 0), (60, 40), (30, 40), (30, 20), (0, 20)]).close().extrude(20, both=True)
