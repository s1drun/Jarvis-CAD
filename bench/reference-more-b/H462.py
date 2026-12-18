import cadquery as cq
pts = [(36.2, 60), (34, 90), (33, 115), (34.2, 145), (36.6, 175), (37, 185)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(34, 0).lineTo(37, 3).lineTo(37, 30).spline(pts, tangents=[(0, 1), (0, 1)], includeCurrent=True)
        .spline([(33, 203), (24, 213), (20, 220)], tangents=[(0, 1), (0, 1)], includeCurrent=True).lineTo(20, 230).lineTo(0, 230).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0)).faces(">Z").shell(-1.5)
