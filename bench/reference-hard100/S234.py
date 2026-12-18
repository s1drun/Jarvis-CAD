import cadquery as cq
body = (cq.Workplane("XY").circle(15).extrude(3).faces(">Z").workplane().circle(7.5).extrude(24)
        .faces(">Z").workplane().circle(15).extrude(3))
result = body.faces(">Z").workplane().hole(8)
