import cadquery as cq
hub = cq.Workplane("XY").circle(7).extrude(15)
wings = cq.Workplane("XY").box(40, 5, 12, centered=(True, True, False)).edges("|Y").fillet(2)
body = hub.union(wings)
body = body.faces(">Z").workplane().hole(6.5)
pocket = cq.Workplane("XY").polygon(6, 10 / 0.8660254).extrude(5)
result = body.cut(pocket)
