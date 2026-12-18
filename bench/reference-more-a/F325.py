import cadquery as cq
import math

plate = cq.Workplane("XY").box(70, 50, 5, centered=(True, True, False)).edges("|Z").fillet(5)
arm = cq.Workplane("XY").workplane(offset=5).circle(10).extrude(120)
stop = cq.Workplane("XY").workplane(offset=125).circle(15).extrude(5)
r = plate.union(arm).union(stop)
result = r.cut(cq.Workplane("XY").pushPoints([(-25, 0), (25, 0)]).circle(2.25).extrude(5))
