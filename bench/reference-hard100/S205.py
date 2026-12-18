import cadquery as cq
base = cq.Workplane("XY").rect(60, 60)
top = cq.Workplane("XY").workplane(offset=40).rect(0.01, 0.01)
result = cq.Workplane("XY").add(cq.Solid.makeLoft([base.val(), top.val()]))
