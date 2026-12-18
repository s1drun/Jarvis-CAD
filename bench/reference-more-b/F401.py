import cadquery as cq
plate = cq.Workplane("XY").box(120, 5, 80, centered=(True, False, False))
shelf = cq.Workplane("XY").box(120, 65, 5, centered=(True, False, False))
slot = cq.Workplane("XY").box(40, 45, 5, centered=(True, False, False)).translate((0, 20, 0))
body = plate.union(shelf).cut(slot)
for x in (-40, 0, 40):
    body = body.cut(cq.Workplane("XY").cylinder(20, 2.5, direct=(0, 1, 0)).translate((x, 2.5, 65)))
result = body
