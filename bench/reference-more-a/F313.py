import cadquery as cq
import math

disc = cq.Workplane("XY").center(6, 0).circle(20).extrude(8)
hub = cq.Workplane("XY").circle(8).extrude(14)
r = disc.union(hub).cut(cq.Workplane("XY").circle(4).extrude(14))
result = r.cut(cq.Workplane("YZ").center(0, 11).circle(1.25).extrude(-10))
