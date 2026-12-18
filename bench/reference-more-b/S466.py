import cadquery as cq
import math
h = 50 * math.sqrt(2 / 3)
pts = [cq.Vector(0, 0, 0), cq.Vector(50, 0, 0), cq.Vector(25, 43.30127, 0), cq.Vector(25, 14.43376, h)]
faces = [cq.Face.makeFromWires(cq.Wire.makePolygon([pts[a], pts[b], pts[c]], close=True))
         for a, b, c in [(0, 1, 2), (0, 1, 3), (1, 2, 3), (2, 0, 3)]]
result = cq.Workplane("XY").add(cq.Solid.makeSolid(cq.Shell.makeShell(faces)))
