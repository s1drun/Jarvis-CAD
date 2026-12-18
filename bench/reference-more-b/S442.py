import cadquery as cq
result = cq.Workplane("XY").polygon(3, 80 / 0.8660254).extrude(5).faces(">Z").workplane().hole(6)
