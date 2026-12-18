import cadquery as cq
result = cq.Workplane("XY").polygon(3, 30 / 0.8660254).extrude(200).faces(">Z").workplane().hole(6)
