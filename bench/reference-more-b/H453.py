import cadquery as cq


def ring(x, a, b):
    return cq.Workplane("YZ").workplane(offset=x).ellipse(a, b).wires().val()


outer = cq.Solid.makeLoft([ring(0, 0.5, 0.5), ring(30, 20, 28), ring(70, 25, 35), ring(120, 20, 25), ring(150, 0.5, 0.5)], False)
inner = cq.Solid.makeLoft([ring(4, 0.5, 0.5), ring(30, 19, 27), ring(70, 24, 34), ring(120, 19, 24), ring(146, 0.5, 0.5)], False)
top = cq.Workplane("XY").rect(400, 100, centered=(False, True)).extrude(40)
result = cq.Workplane("XY").add(outer).intersect(top).cut(cq.Workplane("XY").add(inner))
