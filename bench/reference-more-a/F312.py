import cadquery as cq
import math

prof = cq.Workplane("XZ").polyline([(16.2, 0), (18, 0), (18, 25), (14.5, 35), (14.5, 57), (12.7, 57), (12.7, 35),
                                    (10.5, 35), (10.5, 25), (16.2, 25)]).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
