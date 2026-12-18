import cadquery as cq


def sec(x, w, bottom, top=60):
    r = w / 2
    wp = cq.Workplane("YZ").workplane(offset=x)
    return (wp.moveTo(-r, top).lineTo(-r, bottom + r).threePointArc((0, bottom), (r, bottom + r))
            .lineTo(r, top).close().wires().val())


wires = [sec(0, 50, 0), sec(250, 50, 0), sec(340, 34, 6), sec(385, 12, 20), sec(400, 1, 40)]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, True))
