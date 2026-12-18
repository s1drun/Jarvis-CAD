import cadquery as cq
base = cq.Workplane("XY").box(24, 8, 1.5, centered=(True, True, False))
base = base.cut(cq.Workplane("XY").pushPoints([(-9, 0), (9, 0)]).circle(1).extrude(1.5))
fin = cq.Workplane("XZ").polyline([(-7.5, 1.5), (7.5, 1.5), (4, 19.5), (-4, 19.5)]).close().extrude(0.75, both=True)
for z in (15.5, 11.5, 7.5):
    fin = fin.cut(cq.Workplane("XY").cylinder(10, 0.75, direct=(0, 1, 0)).translate((0, 0, z)))
result = base.union(fin)
