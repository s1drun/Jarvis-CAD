import cadquery as cq
import math

bar = cq.Workplane("YZ").circle(6).extrude(160).translate((-80, 0, 29))
pts = [(-64, 0), (64, 0)]
legs = cq.Workplane("XY").pushPoints(pts).circle(6).extrude(29)
r = bar.union(legs)
result = r.cut(cq.Workplane("XY").pushPoints(pts).circle(1.65).extrude(10))
