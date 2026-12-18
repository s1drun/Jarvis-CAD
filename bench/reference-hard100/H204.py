import cadquery as cq


def bottle(w, r, neck_r, z0, top):
    body = cq.Workplane("XY").workplane(offset=z0).rect(w, w).extrude(100 - z0).edges("|Z").fillet(r)
    sq = cq.Workplane("XY").workplane(offset=100).rect(w, w).val()
    base = sq.fillet2D(r, sq.Vertices())
    ring = cq.Wire.makeCircle(neck_r, cq.Vector(0, 0, 135), cq.Vector(0, 0, 1))
    shoulder = cq.Workplane("XY").add(cq.Solid.makeLoft([base, ring], False))
    neck = cq.Workplane("XY").workplane(offset=135).circle(neck_r).extrude(top - 135)
    return body.union(shoulder).union(neck)


outer = bottle(60, 10, 15, 0, 150)
inner = bottle(57, 8.5, 13.5, 1.5, 151)
result = outer.cut(inner)
