import cadquery as cq
import math
k = math.log(5) / 120
inner = [(10 * math.exp(k * z), z) for z in range(0, 121, 10)]
outer = [(r + 2, z) for r, z in reversed(inner)]
prof = (cq.Workplane("XZ").moveTo(*inner[0]).spline(inner[1:], includeCurrent=True).lineTo(*outer[0])
        .spline(outer[1:], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
