import cadquery as cq
import math

result = cq.Workplane("XZ").polyline([(0, 0), (20, 0), (5, 30), (20, 60), (0, 60)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
