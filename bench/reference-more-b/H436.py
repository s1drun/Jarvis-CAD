import cadquery as cq
outer = cq.Workplane("XY").circle(17.5).workplane(offset=150).rect(40, 8).loft()
inner = cq.Workplane("XY").circle(15.5).workplane(offset=150).rect(36, 4).loft()
result = outer.cut(inner)
