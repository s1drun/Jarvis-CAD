import cadquery as cq
ball = cq.Workplane("XY").sphere(80).translate((0, 0, 60)).intersect(cq.Workplane("XY").rect(200, 200).extrude(200))
torus = cq.Workplane("XY").add(cq.Solid.makeTorus(50, 15, cq.Vector(0, 0, 165), cq.Vector(0, 1, 0)))
arch = torus.intersect(cq.Workplane("XY").workplane(offset=165).rect(200, 200).extrude(100))
legs = cq.Workplane("XY").workplane(offset=110).pushPoints([(-50, 0), (50, 0)]).circle(15).extrude(55)
result = ball.union(legs).union(arch)
