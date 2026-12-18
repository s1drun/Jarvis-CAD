import cadquery as cq
pts = [(50, 0), (57, 25), (60, 50), (55, 85), (45, 120), (40, 150)]
prof = cq.Workplane("XZ").moveTo(0, 0).lineTo(50, 0).spline(pts[1:], includeCurrent=True).lineTo(0, 150).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0)).faces(">Z").shell(-2)
