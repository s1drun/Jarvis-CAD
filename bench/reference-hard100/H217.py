import cadquery as cq
path = (cq.Workplane("XZ").moveTo(-20, 14).lineTo(-20, 20).threePointArc((-10, 30), (0, 20)).lineTo(0, 0)
        .threePointArc((10, -10), (20, 0)).lineTo(20, 6))
result = cq.Workplane("XY").workplane(offset=14).center(-20, 0).circle(2.5).sweep(path)
