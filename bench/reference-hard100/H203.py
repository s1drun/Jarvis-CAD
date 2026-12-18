import cadquery as cq
prof = (cq.Workplane("XY").moveTo(0, 0)
        .spline([(40, 14), (150, 20), (260, 14), (300, 0)], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (1, 0, 0))
