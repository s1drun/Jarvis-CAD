import cadquery as cq
import math

plug = cq.Workplane("XY").circle(18).workplane(offset=15).circle(20).loft()
loop = cq.Workplane("XZ").center(0, 18).rect(20, 6).extrude(2, both=True)
loop = loop.union(cq.Workplane("XZ").center(0, 21).circle(10).extrude(2, both=True))
loop = loop.intersect(cq.Workplane("XY").box(30, 10, 16, centered=(True, True, False)).translate((0, 0, 15)))
r = plug.union(loop)
result = r.cut(cq.Workplane("XZ").center(0, 21).circle(5).extrude(5, both=True))
