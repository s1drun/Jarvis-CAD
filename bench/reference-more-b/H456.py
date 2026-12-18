import cadquery as cq
path = (cq.Workplane("XZ").moveTo(0, 0).lineTo(0, 20).threePointArc((14.645, 55.355), (50, 70))
        .threePointArc((85.355, 84.645), (100, 120)).lineTo(100, 140))
result = cq.Workplane("XY").circle(4).circle(2.5).sweep(path)
