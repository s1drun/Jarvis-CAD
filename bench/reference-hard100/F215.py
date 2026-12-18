import cadquery as cq
block = cq.Workplane("XY").box(50, 30, 10, centered=(True, True, False))
block = block.faces(">Z").workplane().hole(22, 7)
block = block.faces(">Z").workplane().hole(10)
result = block.faces(">Z").workplane().pushPoints([(-20, 0), (20, 0)]).hole(5)
