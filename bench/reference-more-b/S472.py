import cadquery as cq
result = cq.Workplane("XY").polygon(6, 22 / 0.8660254).extrude(40).faces(">Z").workplane().hole(16)
