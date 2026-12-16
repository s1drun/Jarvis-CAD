import cadquery as cq
feet = (cq.Workplane("XY").pushPoints([(-48, 0), (48, 0)]).rect(12, 12).extrude(8)
        .faces("<Z").workplane().pushPoints([(-48, 0), (48, 0)]).hole(4))
arch = (cq.Workplane("XZ").moveTo(-54, 0).lineTo(-54, 8).threePointArc((0, 30), (54, 8)).lineTo(54, 0)
        .lineTo(42, 0).lineTo(42, 4).threePointArc((0, 20), (-42, 4)).lineTo(-42, 0).close()
        .extrude(5, both=True))
result = feet.union(arch).faces("<Z").workplane().pushPoints([(-48, 0), (48, 0)]).hole(4)
