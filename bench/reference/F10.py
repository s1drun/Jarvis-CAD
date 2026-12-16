import cadquery as cq, math
z, m, t = 20, 2, 8
ra, rf = m * (z + 2) / 2, m * (z - 2.5) / 2
pts = []
for i in range(z):
    a = 2 * math.pi * i / z
    for da, r in ((-0.38, rf), (-0.16, ra), (0.16, ra), (0.38, rf)):
        ang = a + da * 2 * math.pi / z
        pts.append((r * math.cos(ang), r * math.sin(ang)))
result = cq.Workplane("XY").polyline(pts).close().extrude(t).faces(">Z").workplane().hole(8)
