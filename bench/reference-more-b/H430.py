import cadquery as cq
wing = (cq.Workplane("XZ").moveTo(0, 0).threePointArc((30, 8), (60, 0)).lineTo(60, -2)
        .threePointArc((30, 6), (0, -2)).close().extrude(100, both=True))
plate = cq.Workplane("XY").box(70, 2, 40).translate((30, 101, -5))
result = wing.union(plate).union(plate.translate((0, -202, 0)))
