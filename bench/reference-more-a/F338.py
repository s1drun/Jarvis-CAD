import cadquery as cq
import math

run = cq.Workplane("YZ").circle(10).extrude(30, both=True)
br = cq.Workplane("XZ").circle(10).extrude(-30)
r = run.union(br)
r = r.cut(cq.Workplane("YZ").circle(8).extrude(30, both=True))
result = r.cut(cq.Workplane("XZ").circle(8).extrude(-30))
