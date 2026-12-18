import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(40, 0).lineTo(40, 20).threePointArc((45.858, 34.142), (60, 40)).lineTo(60, 38)
        .threePointArc((47.272, 32.728), (42, 20)).lineTo(42, 0).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
