import cadquery as cq
import math

heart = (cq.Workplane("XY").moveTo(0, -30).lineTo(-29, 2).threePointArc((-17.5, 20), (0, 10))
         .threePointArc((17.5, 20), (29, 2)).close())
inner = heart.extrude(18)
wall = (cq.Workplane("XY").moveTo(0, -30).lineTo(-29, 2).threePointArc((-17.5, 20), (0, 10))
        .threePointArc((17.5, 20), (29, 2)).close().offset2D(1.2, "intersection").extrude(18))
lip = (cq.Workplane("XY").workplane(offset=16).moveTo(0, -30).lineTo(-29, 2).threePointArc((-17.5, 20), (0, 10))
       .threePointArc((17.5, 20), (29, 2)).close().offset2D(4.2, "intersection").extrude(2))
result = wall.union(lip).cut(inner)
