import cadquery as cq
outer = cq.Workplane("XZ").polyline([(0, 0), (15, 0), (15, 25), (12.5, 25), (5, 85), (0, 85)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
ribs = cq.Workplane("XY").polarArray(16, 0, 360, 6).rect(2.5, 2).extrude(25)
inner = cq.Workplane("XZ").polyline([(0, -1), (9.5, -1), (9.5, 25), (3, 80), (1.5, 80), (1.5, 86), (0, 86)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
result = outer.union(ribs).cut(inner)
