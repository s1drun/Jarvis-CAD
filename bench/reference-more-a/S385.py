import cadquery as cq
import math

result = cq.Workplane("XY").circle(30).extrude(10).union(cq.Workplane("XY").box(20, 20, 25, centered=(True, True, False)))
