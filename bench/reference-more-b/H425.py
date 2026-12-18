import cadquery as cq
prof = cq.Workplane("XZ").moveTo(0, -140).threePointArc((85, 0), (0, 140)).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
