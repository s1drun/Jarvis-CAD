import cadquery as cq
plate = cq.Workplane("XY").box(40, 4, 60, centered=(True, False, False))
plate = plate.faces("<Y").workplane(centerOption="CenterOfBoundBox").pushPoints([(0, 15), (0, -15)]).hole(4)
arm = cq.Workplane("XY").box(10, 26, 6, centered=(True, False, False)).translate((0, 4, 5))
tip = cq.Workplane("XY").box(10, 6, 15, centered=(True, False, False)).translate((0, 24, 5))
result = plate.union(arm).union(tip)
