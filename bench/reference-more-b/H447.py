import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(30, 0).lineTo(30, 8).lineTo(7.5, 8).lineTo(7.5, 68)
        .spline([(25, 80), (36, 100), (40, 125), (40, 140)], includeCurrent=True).lineTo(0, 140).close())
body = prof.revolve(360, (0, 0, 0), (0, 1, 0))
cav = (cq.Workplane("XZ").moveTo(0, 72).spline([(23, 82), (34, 101), (38, 125), (38, 141)], includeCurrent=True)
       .lineTo(0, 141).close().revolve(360, (0, 0, 0), (0, 1, 0)))
result = body.cut(cav)
