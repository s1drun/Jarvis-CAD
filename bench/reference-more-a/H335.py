import cadquery as cq
import math

jug = cq.Workplane("XY").circle(50).workplane(offset=140).circle(55).loft()
cav = cq.Workplane("XY").workplane(offset=3).circle(47.607).workplane(offset=138).circle(52.536).loft()
jug = jug.cut(cav)
path = cq.Workplane("XZ").moveTo(52.5, 105).lineTo(60, 105).threePointArc((90, 75), (60, 45)).lineTo(52.5, 45)
prof = cq.Workplane(cq.Plane(origin=(52.5, 0, 105), xDir=(0, 0, 1), normal=(1, 0, 0))).rect(10, 16)
handle = prof.sweep(path)
result = jug.union(handle)
