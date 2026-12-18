import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(5, 0).lineTo(11, 0)
        .spline([(14, 30), (15, 60), (14, 90), (11, 120)], includeCurrent=True).lineTo(5, 120).close())
grip = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = grip.cut(cq.Workplane("XY").circle(5).extrude(140).translate((0, 0, -10)))
