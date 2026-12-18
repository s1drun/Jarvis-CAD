import cadquery as cq
pts = [(10, 0), (12, 20), (14.5, 50), (15, 70), (13.5, 90), (9, 103), (4, 108.5)]
prof = cq.Workplane("XZ").moveTo(0, 0).lineTo(*pts[0]).spline(pts[1:], includeCurrent=True).threePointArc((1.5, 109.8), (0, 110)).close()
body = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = body.cut(cq.Workplane("XY").circle(3).extrude(40))
