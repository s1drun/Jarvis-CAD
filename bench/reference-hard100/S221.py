import cadquery as cq
body = cq.Workplane("XY").circle(30).extrude(20)
body = body.faces(">Z").workplane().hole(40, 10)
result = body.faces(">Z").workplane().hole(10)
