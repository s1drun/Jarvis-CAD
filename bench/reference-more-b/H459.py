import cadquery as cq
path = (cq.Workplane("XZ").moveTo(-75, 0).lineTo(-75, 40).threePointArc((-69.142, 54.142), (-55, 60)).lineTo(55, 60)
        .threePointArc((69.142, 54.142), (75, 40)).lineTo(75, 0))
bar = cq.Workplane("XY", origin=(-75, 0, 0)).circle(12.5).sweep(path)
pads = cq.Workplane("XY").workplane(offset=-5).pushPoints([(-75, 0), (75, 0)]).circle(20).extrude(5)
result = bar.union(pads)
