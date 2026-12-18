import cadquery as cq
inner = [(15, 0), (15, 20), (10, 28), (5, 35), (9, 45), (14, 58), (18, 70), (20, 80)]
outer = [(r + 2, z) for r, z in reversed(inner)]
prof = (cq.Workplane("XZ").moveTo(*inner[0]).spline(inner[1:], includeCurrent=True).lineTo(*outer[0])
        .spline(outer[1:], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
