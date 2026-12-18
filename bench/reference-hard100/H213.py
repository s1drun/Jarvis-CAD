import cadquery as cq
# wall section (radius, height): flat inside at r=50, rounded lip on top, thin trailing edge at the bottom
pts = [(50.6, 0.3), (50, 8), (50, 22), (50.6, 27.5), (52.5, 30), (54.6, 29), (56, 24), (55.2, 14), (52.6, 3)]
prof = cq.Workplane("XZ").moveTo(51.2, 0).spline(pts + [(51.2, 0)], includeCurrent=True, periodic=False).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
