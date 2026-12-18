import cadquery as cq
import math

prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(25, 0).lineTo(25, 125)
        .spline([(16, 138), (12.5, 150)], includeCurrent=True).lineTo(12.5, 195).threePointArc((8.84, 203.84), (0, 207.5)).close())
half = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = half.union(half.mirror("XY"))
