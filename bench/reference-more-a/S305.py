import cadquery as cq
import math

result = cq.Workplane("XY").polyline([(-20, 26), (20, 26), (20, 30), (-20, 30)]).close().extrude(120).union(
    cq.Workplane("XY").polyline([(-2, 0), (2, 0), (2, 26.5), (-2, 26.5)]).close().extrude(120))
