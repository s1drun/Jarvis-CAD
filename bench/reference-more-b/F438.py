import cadquery as cq
base = cq.Workplane("XY").box(80, 20, 5, centered=(True, True, False))
ups = cq.Workplane("XY").pushPoints([(-37.5, 0), (37.5, 0)]).rect(5, 20).extrude(80)
notch = cq.Workplane("XY").cylinder(90, 4.5, direct=(1, 0, 0)).translate((0, 0, 80))
result = base.union(ups).cut(notch)
