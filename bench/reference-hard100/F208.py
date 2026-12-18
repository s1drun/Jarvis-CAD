import cadquery as cq
# revolved outline: barbed 19 mm end, a collar, barbed 13 mm end
pts = [(0, 0), (9.0, 0)]
for i in range(3):  # three barbs on the big end
    z = i * 11
    pts += [(10.5, z + 9), (9.0, z + 9), (9.0, z + 11)] if i < 2 else [(10.5, z + 9), (9.0, z + 9)]
pts += [(9.0, 35), (12, 35), (12, 43), (6.2, 43)]
for i in range(3):  # three barbs on the small end
    z = 43 + i * 11
    pts += [(7.4, z + 9), (6.2, z + 9)] + ([(6.2, z + 11)] if i < 2 else [])
pts += [(6.2, 80), (0, 80)]
body = cq.Workplane("XZ").polyline(pts).close().revolve(360, (0, 0, 0), (0, 1, 0))
bore = cq.Workplane("XY").circle(4).extrude(100).translate((0, 0, -10))
result = body.cut(bore)
