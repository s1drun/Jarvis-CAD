import cadquery as cq


def sec(r, chord, t, ang):
    return cq.Workplane("YZ").workplane(offset=r).transformed(rotate=(0, 0, ang)).rect(chord, t).wires().val()


blade = cq.Workplane("XY").add(cq.Solid.makeLoft([sec(4, 10, 2, 45), sec(15, 10, 1.8, 30), sec(25, 7, 1.4, 18)], False))
hub = cq.Workplane("XY").circle(5).extrude(6, both=True)
r = hub.union(blade).union(blade.rotate((0, 0, 0), (0, 0, 1), 180))
result = r.cut(cq.Workplane("XY").circle(1.5).extrude(10, both=True))
