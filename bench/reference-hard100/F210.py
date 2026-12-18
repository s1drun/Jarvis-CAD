import cadquery as cq
plate = cq.Workplane("XY").box(40, 20, 4, centered=(True, True, False)).translate((0, 0, 2))
rib = cq.Workplane("XY").box(40, 6, 2, centered=(True, True, False))
result = plate.union(rib).faces(">Z").workplane().hole(5.5)
