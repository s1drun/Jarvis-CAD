import cadquery as cq
path = cq.Workplane("XZ").moveTo(0, 0).threePointArc((9.046, 51.303), (35.093, 96.418)).lineTo(73.66, 142.38)
result = cq.Workplane("XY").circle(7.5).circle(5.5).sweep(path)
