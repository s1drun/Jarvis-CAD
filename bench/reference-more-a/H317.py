import cadquery as cq
import math

dish = cq.Workplane("XY").circle(60).extrude(13).cut(cq.Workplane("XY").workplane(offset=3).circle(57).extrude(10))
cone = cq.Workplane("XY").add(cq.Solid.makeCone(30, 1, 50, cq.Vector(0, 0, 3)))
rib = cq.Workplane("XZ").polyline([(0, 3), (33, 3), (4, 53), (0, 53)]).close().extrude(1.5, both=True)
ribs = rib
for i in range(1, 8):
    ribs = ribs.union(rib.rotate((0, 0, 0), (0, 0, 1), 45 * i))
result = dish.union(cone).union(ribs)
