import cadquery as cq
body = cq.Workplane("XZ").moveTo(0, 0).lineTo(30, 0).lineTo(30, 50).spline([(22, 85), (12.5, 105)], includeCurrent=True).lineTo(12.5, 120).lineTo(0, 120).close()
result = body.revolve(360, (0, 0, 0), (0, 1, 0)).faces(">Z").shell(-2)
