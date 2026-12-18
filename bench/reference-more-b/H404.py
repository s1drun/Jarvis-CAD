import cadquery as cq


def ring(x, a, b):
    return cq.Workplane("YZ").workplane(offset=x).ellipse(a, b).wires().val()


outer = cq.Solid.makeLoft([ring(0, 0.6, 0.4), ring(100, 26, 18), ring(300, 40, 25), ring(500, 26, 18), ring(600, 0.6, 0.4)], False)
inner = cq.Solid.makeLoft([ring(12, 0.6, 0.4), ring(100, 24.5, 16.5), ring(300, 38.5, 23.5), ring(500, 24.5, 16.5), ring(588, 0.6, 0.4)], False)
body = cq.Workplane("XY").add(outer).cut(cq.Workplane("XY").add(inner))
cockpit = cq.Workplane("XY").center(300, 0).ellipse(75, 30).extrude(40)
result = body.cut(cockpit)
