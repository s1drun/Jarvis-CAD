import cadquery as cq
r = cq.Workplane("XY").box(40, 40, 3, centered=(True, True, False))
pin = cq.Workplane("XZ").polyline([(0, 2.9), (1.5, 2.9), (1, 18), (0, 18)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
for i in range(7):
    for j in range(7):
        r = r.union(pin.translate((-16.5 + 5.5 * i, -16.5 + 5.5 * j, 0)))
result = r
