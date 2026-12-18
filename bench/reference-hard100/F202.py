import cadquery as cq
# profile in XZ: wall leg x 0..5, shelf leg on top z 145..150, a 5 mm brace between them
wall = cq.Workplane("XZ").polyline([(0, 0), (5, 0), (5, 145), (120, 145), (120, 150), (0, 150)]).close()
body = wall.extrude(-25)
brace = (cq.Workplane("XZ").polyline([(5, 22), (5, 30), (92, 145), (100, 145)]).close().extrude(-25))
body = body.union(brace)
# wall holes go along X, shelf holes along Z
for z in (60, 115):
    body = body.cut(cq.Workplane("YZ").center(12.5, z).circle(2.5).extrude(10).translate((-2, 0, 0)))
for x in (50, 108):
    body = body.cut(cq.Workplane("XY").center(x, 12.5).circle(2.5).extrude(10).translate((0, 0, 142)))
result = body
