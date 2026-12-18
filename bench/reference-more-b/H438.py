import cadquery as cq
pts = [(12, 6), (20, 20), (24.5, 45), (25, 75), (22, 130), (14, 200), (5, 250)]
prof = cq.Workplane("XZ").moveTo(0, 0).spline(pts, includeCurrent=True).lineTo(0, 250).close()
body = prof.revolve(360, (0, 0, 0), (0, 1, 0))
ipts = [(10.5, 7.5), (18.5, 21), (23, 45), (23.5, 75), (20.5, 130), (12.5, 200), (3.5, 250), (3.4, 252)]
iprof = cq.Workplane("XZ").moveTo(0, 1.5).spline(ipts, includeCurrent=True).lineTo(0, 252).close()
result = body.cut(iprof.revolve(360, (0, 0, 0), (0, 1, 0)))
