import cadquery as cq
outer = cq.Workplane("XY").rect(100, 100).workplane(offset=130).circle(75).loft()
inner = cq.Workplane("XY").workplane(offset=4).rect(95.5, 95.5).workplane(offset=126).circle(72.5).loft()
r = outer.cut(inner)
r = r.cut(cq.Workplane("XY").pushPoints([(0, 0), (25, 0), (-25, 0), (0, 25), (0, -25)]).circle(4).extrude(4))
result = r
