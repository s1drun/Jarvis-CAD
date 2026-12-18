import cadquery as cq
import math

result = cq.Workplane("XY").box(60, 60, 40).cut(cq.Workplane("YZ").rect(30, 30).extrude(40, both=True))
