import cadquery as cq
result = cq.Workplane("XY").polygon(6, 17 / 0.8660254).extrude(8).faces(">Z").workplane().hole(10)
