import cadquery as cq
r = cq.Workplane("XY").circle(25).extrude(5)
fin = cq.Workplane("XY").box(17, 1.5, 30, centered=(False, True, False)).translate((8, 0, 5))
for i in range(16):
    r = r.union(fin.rotate((0, 0, 0), (0, 0, 1), i * 22.5))
r = r.intersect(cq.Workplane("XY").circle(25).extrude(40))
result = r.cut(cq.Workplane("XY").circle(3).extrude(40))
