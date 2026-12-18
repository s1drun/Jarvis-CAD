import cadquery as cq
# half profile (radius, height) revolved about Z, V groove 6 wide and 5 deep in the middle
pts = [(10, 0), (20, 0), (20, 3), (15, 6), (20, 9), (20, 12), (10, 12)]
body = cq.Workplane("XZ").polyline(pts).close().revolve(360, (0, 0, 0), (0, 1, 0))
body = body.union(cq.Workplane("XY").circle(10.5).extrude(12))
result = body.faces(">Z").workplane().hole(8)
