import cadquery as cq
r = cq.Workplane("XY").box(200, 60, 20, centered=(True, True, False)).edges("|X and >Z").fillet(10)
r = r.faces(">Z").workplane().pushPoints([(-80, 0), (0, 0), (80, 0)]).cskHole(5, 10, 90)
result = r
