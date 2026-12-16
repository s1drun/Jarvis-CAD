import cadquery as cq
r, wire_r, turns = 9.0, 1.0, 5
pitch = (30 - 2 * wire_r) / turns
helix = cq.Wire.makeHelix(pitch=pitch, height=pitch * turns, radius=r)
profile = cq.Workplane("XZ").center(r, 0).circle(wire_r)
result = profile.sweep(cq.Workplane("XY").add(helix), isFrenet=True).translate((0, 0, wire_r))
