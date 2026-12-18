import cadquery as cq
foot = cq.Workplane("XY").circle(10).extrude(2)
post = cq.Workplane("XY").workplane(offset=2).circle(3.5).extrude(12)
body = foot.union(post)
result = body.faces(">Z").workplane().hole(2.5, 8)
