import cadquery as cq
import math

hub = cq.Workplane("XY").circle(12.5).extrude(20)
arm = cq.Workplane("YZ").center(0, 10).circle(7).workplane(offset=40).circle(4).loft()
ball = cq.Workplane("XY").sphere(6).translate((40, 0, 10))
one = arm.union(ball)
r = hub
for i in range(4):
    r = r.union(one.rotate((0, 0, 0), (0, 0, 1), 90 * i))
result = r.cut(cq.Workplane("XY").rect(8, 8).extrude(20))
