import cadquery as cq
rim = cq.Workplane("XY").circle(15).circle(12).extrude(10)
hub = cq.Workplane("XY").circle(4).extrude(10)
body = rim.union(hub)
for i in range(5):
    spoke = cq.Workplane("XY").box(10, 3, 6, centered=(False, True, False)).translate((3, 0, 2))
    body = body.union(spoke.rotate((0, 0, 0), (0, 0, 1), i * 72))
result = body.faces(">Z").workplane().hole(3)
