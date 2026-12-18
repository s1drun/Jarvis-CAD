import cadquery as cq
import math
R, L = 20, 120
rho = (R * R + L * L) / (2 * R)
out = [(math.sqrt(rho ** 2 - z ** 2) - (rho - R), z) for z in range(0, 120, 10)]
prof = cq.Workplane("XZ").moveTo(0, 0).lineTo(*out[0]).spline(out[1:] + [(0, 120)], includeCurrent=True).close()
cone = prof.revolve(360, (0, 0, 0), (0, 1, 0))
inn = [(r - 1.5, z) for r, z in out if r > 3]
iprof = cq.Workplane("XZ").moveTo(0, -1).lineTo(inn[0][0], -1).spline(inn, includeCurrent=True).lineTo(0, inn[-1][1]).close()
body = cone.union(cq.Workplane("XY").workplane(offset=-30).circle(19).extrude(31))
body = body.cut(iprof.revolve(360, (0, 0, 0), (0, 1, 0)))
result = body.cut(cq.Workplane("XY").workplane(offset=-30).circle(17.5).extrude(30)).translate((0, 0, 30))
