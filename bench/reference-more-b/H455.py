import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(25, 15).lineTo(25, 105).threePointArc((29.393, 115.607), (40, 120)).lineTo(40, 117)
        .threePointArc((31.515, 113.485), (28, 105)).lineTo(28, 15).threePointArc((31.515, 6.515), (40, 3)).lineTo(40, 0)
        .threePointArc((29.393, 4.393), (25, 15)).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
