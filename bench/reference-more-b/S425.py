import cadquery as cq
result = cq.Workplane("XY").box(50, 50, 50).cut(cq.Workplane("XY").box(46, 46, 46))
