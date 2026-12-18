import cadquery as cq
sleeve = cq.Workplane("XY").circle(15.5).extrude(30)
ball = cq.Workplane("XY").sphere(20).translate((0, 0, 42))
socket = cq.Workplane("XY").circle(12.6).extrude(30)
result = sleeve.union(ball).cut(socket)
