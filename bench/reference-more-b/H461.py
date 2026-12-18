import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(0, 22.5).spline([(50, 17), (104, 6)], includeCurrent=True)
        .threePointArc((110, 0), (104, -6)).spline([(50, -17), (0, -22.5)], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
