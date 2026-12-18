import cadquery as cq
wp = cq.Workplane("XZ").moveTo(11, 0).lineTo(19, 0).lineTo(19, 5).lineTo(16, 5)
for zc in (30, 55, 80, 105):
    wp = wp.lineTo(16, zc - 7).threePointArc((14, zc), (16, zc + 7))
prof = wp.lineTo(16, 130).lineTo(11, 130).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
