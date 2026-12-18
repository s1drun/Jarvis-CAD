import cadquery as cq
import math

disc = cq.Workplane("XZ").circle(22.5).extrude(-6)
arm = cq.Workplane("XZ").circle(11).extrude(-66)
r = disc.union(arm)
r = r.cut(cq.Workplane("XZ").pushPoints([(0, -15), (0, 15)]).circle(2.25).extrude(-6))
result = r.cut(cq.Workplane("YZ").center(56, 0).circle(8.15).extrude(-12).translate((11, 0, 0)))
