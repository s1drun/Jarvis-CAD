import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(10, 0).lineTo(10, 25).threePointArc((11.464, 28.536), (15, 30))
        .lineTo(25, 30).threePointArc((18.12, 42.49), (0, 50)).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0)).cut(cq.Workplane("XY").circle(2.5).extrude(20))
