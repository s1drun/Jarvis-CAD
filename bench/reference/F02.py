import cadquery as cq
# horizontal leg along X, vertical leg along Z, both 40 wide in Y
base = cq.Workplane("XY").box(60, 40, 5, centered=(False, True, False))
wall = cq.Workplane("XY").box(5, 40, 60, centered=(False, True, False))
result = base.union(wall)
result = result.faces(">Z[-2]").workplane(centerOption="CenterOfBoundBox").pushPoints([(0, -10), (0, 10)]).hole(5)
result = (result.faces("<X").workplane(centerOption="CenterOfBoundBox")
          .pushPoints([(-10, 5), (10, 5)]).hole(5))
