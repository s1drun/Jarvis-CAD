import cadquery as cq
result = cq.Workplane("XY").slot2D(200, 30).extrude(3).faces(">Z").workplane().pushPoints([(-85, 0), (85, 0)]).hole(6)
