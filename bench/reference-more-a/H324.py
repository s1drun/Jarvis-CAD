import cadquery as cq
import math

s1 = cq.Sketch().rect(260, 160).vertices().fillet(10)
s2 = cq.Sketch().rect(300, 200).vertices().fillet(10).moved(cq.Location(cq.Vector(0, 0, 40)))
outer = cq.Workplane("XY").placeSketch(s1, s2).loft()
result = outer.faces(">Z").shell(-2.5)
