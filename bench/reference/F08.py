import cadquery as cq
outer = cq.Workplane("XY").box(56, 25, 30, centered=(True, True, False))
inner = cq.Workplane("XY").box(50, 25, 27, centered=(True, True, False)).translate((0, 0, 3))
result = outer.cut(inner).faces("<Z").workplane().pushPoints([(-12, 0), (12, 0)]).hole(4)
