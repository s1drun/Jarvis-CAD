import cadquery as cq


def hull(half_len, half_w, depth, rocker, lift):
    """Lens-shaped plan, a curved keel line (rocker) and a round bottom, as the meet of three extrusions."""
    sag = half_w
    r_plan = (half_len ** 2 + sag ** 2) / (2 * sag)
    a = cq.Workplane("XY").circle(r_plan).extrude(200).translate((0, -(r_plan - sag), lift - 50))
    b = cq.Workplane("XY").circle(r_plan).extrude(200).translate((0, r_plan - sag, lift - 50))
    plan = a.intersect(b)
    r_side = (half_len ** 2 + rocker ** 2) / (2 * rocker)
    side = cq.Workplane("XZ").center(0, lift + r_side).circle(r_side).extrude(100, both=True)
    r_sec = (35 ** 2 + 20 ** 2) / 40.0
    sec = cq.Workplane("YZ").center(0, 40.625).circle(r_sec - (lift and 2)).extrude(300, both=True)
    top = cq.Workplane("XY").box(500, 200, depth + 50, centered=(True, True, False)).translate((0, 0, lift - 50))
    return plan.intersect(side).intersect(sec).intersect(top).translate((0, 0, 0))


outer = hull(200, 35, 30, 25, 0).intersect(cq.Workplane("XY").box(500, 200, 30, centered=(True, True, False)))
inner = hull(197, 33, 60, 25, 2)
result = outer.cut(inner)
