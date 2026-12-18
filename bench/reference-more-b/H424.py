import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(0, 30).spline([(70, 28.5), (122, 25)], includeCurrent=True)
        .threePointArc((132.2, 21), (135, 12)).lineTo(135, 0).lineTo(133, 0).lineTo(133, 12)
        .threePointArc((130.4, 19.6), (122, 23)).spline([(70, 26.5), (0, 28)], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
