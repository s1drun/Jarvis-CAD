import cadquery as cq
inner = [(15, 0), (13, 15), (9, 32), (7.5, 40), (9, 55), (12, 75), (15, 100)]
outer = [(r + 2, z) for r, z in reversed(inner)]
prof = (cq.Workplane("XZ").moveTo(*inner[0]).spline(inner[1:], includeCurrent=True).lineTo(*outer[0])
        .spline(outer[1:], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
