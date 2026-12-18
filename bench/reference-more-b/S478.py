import cadquery as cq
result = cq.Workplane("XY").slot2D(50, 20).extrude(3).faces(">Z").workplane().pushPoints([(-15, 0), (15, 0)]).hole(10)
