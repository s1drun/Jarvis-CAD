import cadquery as cq
import math

cup = cq.Workplane("XY").sphere(70).intersect(cq.Workplane("XY").box(150, 150, 75, centered=(True, True, False)))
cup = cup.cut(cq.Workplane("XY").sphere(66))
sock = cq.Workplane("XY").workplane(offset=60).circle(15).extrude(50)
r = cup.union(sock)
result = r.cut(cq.Workplane("XY").workplane(offset=70).circle(11).extrude(41))
