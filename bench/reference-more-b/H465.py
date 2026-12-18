import cadquery as cq


def ring(x, a, b):
    return cq.Workplane("YZ").workplane(offset=x).ellipse(a, b).wires().val()


body = cq.Solid.makeLoft([ring(0, 0.8, 1.2), ring(2, 3, 4.5), ring(10, 5.2, 8.5), ring(27, 6, 10), ring(55, 3.8, 6), ring(80, 0.3, 0.4)], False)
result = cq.Workplane("XY").add(body).cut(cq.Workplane("XY").cylinder(20, 1, direct=(0, 1, 0)).translate((6, 0, 0)))
