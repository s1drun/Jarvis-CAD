import cadquery as cq
# side profile: the square minus a quarter circle centred at its top back corner (0, 50)
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(50, 0).lineTo(50, 50)
        .threePointArc((50 * 0.7071068, 50 - 50 * 0.7071068), (0, 0)).close())
result = prof.extrude(-40)
