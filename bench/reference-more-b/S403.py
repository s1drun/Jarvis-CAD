import cadquery as cq
result = cq.Workplane("XY").polygon(6, 5.5 / 0.8660254).extrude(10).faces(">Z").workplane().hole(2.5)
