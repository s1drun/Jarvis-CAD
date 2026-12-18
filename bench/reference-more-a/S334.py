import cadquery as cq
import math

result = cq.Workplane("YZ").polyline([(-20, 0), (20, 0), (20, 20), (0, 35), (-20, 20)]).close().extrude(40, both=True)
