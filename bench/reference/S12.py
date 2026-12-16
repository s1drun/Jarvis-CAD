import cadquery as cq
result = (cq.Workplane("XY").box(60, 60, 4).faces(">Z").workplane().hole(22)
          .faces(">Z").workplane().rect(45, 45, forConstruction=True).vertices().hole(3.2))
