import cadquery as cq
path = cq.Workplane("XZ").moveTo(-10, 50).lineTo(-10, 0).threePointArc((0, -10), (10, 0)).lineTo(10, 40)
result = cq.Workplane("XY", origin=(-10, 0, 50)).circle(1.5).sweep(path, transition="round")
