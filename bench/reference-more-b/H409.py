import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(32.5, 0).lineTo(32.5, 65).threePointArc((33.964, 68.536), (37.5, 70))
        .threePointArc((41.036, 68.536), (42.5, 65)).lineTo(40.5, 65).threePointArc((39.621, 67.121), (37.5, 68))
        .threePointArc((35.379, 67.121), (34.5, 65)).lineTo(34.5, 0).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
