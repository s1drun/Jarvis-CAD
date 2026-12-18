import cadquery as cq
shank = cq.Workplane("XY").circle(3).extrude(80)
ring = cq.Workplane("XY").add(cq.Solid.makeTorus(6, 1.5, cq.Vector(0, 0, 86), cq.Vector(0, 1, 0)))
arms = cq.Workplane("XY").add(cq.Solid.makeTorus(30, 3, cq.Vector(0, 0, 30), cq.Vector(0, 1, 0)))
arms = arms.intersect(cq.Workplane("XY").workplane(offset=-10).rect(100, 20).extrude(40))
cone = cq.Workplane("XZ").polyline([(0, 0), (5, 0), (0, 12)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
result = shank.union(ring).union(arms).union(cone.translate((-30, 0, 30))).union(cone.translate((30, 0, 30)))
