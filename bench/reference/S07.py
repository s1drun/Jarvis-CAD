import cadquery as cq
result = cq.Workplane("XY").polygon(6, 30 / 0.8660254).extrude(20).faces(">Z").workplane().hole(12)
