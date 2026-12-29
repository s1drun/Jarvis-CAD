"""Live 2026-12-18, after a strength test: "make it stronger" on hull_v3 (a part he had opened, so Jarvis had no
history of it) set the walls to 8 mm with set_dimension, and an undo then took back the wrong steps: a dimension or
material change never entered the undo history, so "undo" deleted the step before it (or his own newest feature)
and the walls stayed 8 mm. Also: a run of tools must not reach SolidWorks while an import into it hasn't returned."""

import threading

from fake_cad import FakeApp, FakePart
from jarvis.tools import registry
from jarvis.tools.cad import ACTIONS, SIM_SW_BUSY, Cad

HULL = [("Loft1", "Blend"), ("Shell1", "Shell"), ("Sketch4", "ProfileFeature"), ("Boss-Extrude1", "Extrusion"),
        ("Sketch5", "ProfileFeature"), ("Boss-Extrude2", "Extrusion")]


def cad(part):
    app = FakeApp(part)
    return Cad(connect=lambda: app, desktop_live=lambda: True), app


def build(c, **args):
    return c.run("cad_build", args)


def deletes(p):
    return [x for x in p.calls if x[0] == "delete"]


def hull():
    return FakePart(title="rowing boat - hull_v3.SLDPRT", features=HULL, dims=[("D1@Shell1", 0.006, False)])


def test_undo_after_a_dimension_change_sets_it_back_and_deletes_nothing():
    # the live case: he had opened hull_v3, so Jarvis had no history; "walls to 8 mm", then "undo"
    p = hull()
    c, _ = cad(p)
    assert build(c, action="set_dimension", name="D1@Shell1", value=8) == "Set D1@Shell1 to 8 mm, sir."
    assert build(c, action="undo") == "Undid the change of D1@Shell1, sir: it is 6 mm again."
    assert p.calls[-1] == ("set_dimension", "D1@Shell1", 0.006)
    assert deletes(p) == [] and p.feature_names() == [n for n, _ in HULL]  # the seat's extrusion is still there
    assert dict((n, v) for n, v, _ in p.dimensions())["D1@Shell1"] == 0.006


def test_undo_after_a_batch_with_a_change_takes_back_the_newest_step_first():
    p = hull()
    c, _ = cad(p)
    build(c, steps=[{"action": "set_dimension", "name": "D1@Shell1", "value": 8},
                    {"action": "sketch", "plane": "right", "shapes": [{"type": "outline", "closed": False,
                                                                        "points": [[-200, 300], [200, 300]]}]}])
    assert build(c, action="undo") == "Undid the sketch, sir."
    assert deletes(p) == [("delete", ["Sketch3"])]  # the fake numbers after its 2 sketches
    assert build(c, action="undo") == "Undid the change of D1@Shell1, sir: it is 6 mm again."
    assert len(deletes(p)) == 1  # nothing of his deleted


def test_undo_after_an_angle_change_says_degrees():
    p = FakePart(features=[("Plane1", "RefPlane")], dims=[("D1@Plane1", 0.5235987756, True)])
    c, _ = cad(p)
    build(c, action="set_dimension", name="D1@Plane1", value=45)
    assert build(c, action="undo") == "Undid the change of D1@Plane1, sir: it is 30 degrees again."


def test_undo_after_a_material_change_puts_the_old_one_back():
    p = FakePart(features=[("Boss-Extrude1", "Extrusion")], material="ABS")
    c, _ = cad(p)
    build(c, action="material", name="6061 Alloy")
    assert build(c, action="undo") == "Undid the change of material, sir: it is ABS again."
    assert p.material() == "ABS" and deletes(p) == []


def test_a_material_given_to_a_part_that_had_none_cant_be_taken_off_and_stays_undoable():
    p = FakePart(features=[("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    build(c, action="material", name="ABS")
    said = build(c, action="undo")
    assert "had no material before" in said and deletes(p) == []
    assert p.material() == "ABS"


def test_undo_skips_steps_whose_features_are_already_gone():
    # a step of mine he deleted himself (or cad_api did): undo must not claim it, nor fall to an older step's sake
    p = FakePart(features=[("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    build(c, action="sketch_rectangle", width=10, height=10)
    build(c, action="extrude", depth=5)
    p.delete_features(["Boss-Extrude2"])  # gone by another hand
    p.calls.clear()
    assert build(c, action="undo") == "Undid the rectangle, sir."
    assert deletes(p) == [("delete", ["Sketch1"])]


def test_delete_removes_named_features_and_their_history():
    # the live pipe: a new section was built into the same part, and the old one had to go; undo can only take back
    # the newest step, so the brain needs a way to remove the old features by name
    p = FakePart(title="Pipe.SLDPRT", features=[("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    build(c, action="sketch_rectangle", width=30, height=30)
    build(c, action="extrude", depth=100)
    assert build(c, action="delete", features=["Boss-Extrude1", "sketch1"]) == (
        "Removed Boss-Extrude1 and Sketch1, sir. A removal can't be undone by me.")
    assert p.feature_names() == ["Sketch2", "Boss-Extrude2"]
    assert build(c, action="undo") == "Undid the extrusion, sir."  # still the newest step of mine


def test_delete_of_a_step_of_mine_drops_it_from_the_undo_history():
    p = FakePart(features=[("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    build(c, action="sketch_rectangle", width=10, height=10)
    build(c, action="extrude", depth=5)
    build(c, action="delete", features="Boss-Extrude2")
    assert build(c, action="undo") == "Undid the rectangle, sir."


def test_delete_refuses_names_the_part_hasnt_and_deletes_nothing():
    p = FakePart(features=[("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    said = build(c, action="delete", features=["Boss-Extrude1", "Fillet9"])
    assert "There is no feature called Fillet9" in said and "Boss-Extrude1" in said
    assert deletes(p) == []
    assert "Which features" in build(c, action="delete")


def test_delete_is_a_listed_action_and_the_description_tells_undo_from_delete():
    assert "delete" in ACTIONS
    spec = next(t for t in registry.TOOLS if t["name"] == "cad_build")
    text = spec["description"]
    assert "undo: take back my newest step only" in text
    assert "delete: features by name" in text


def test_the_rib_description_and_failure_say_how_to_rib_a_part_without_a_flat_top():
    # live 2026-12-18: hull_v3's rim is curved (20 to 482 mm high) and its only flat faces looking up are the floor
    # and the two seats (separate bodies), so "a line at the top of the walls" had nowhere to go and the rib failed
    spec = next(t for t in registry.TOOLS if t["name"] == "cad_build")
    assert "upright plane across it" in spec["description"]
    p = FakePart(features=[("Shell1", "Shell")], fail={"rib": "SolidWorks wouldn't make a rib from Sketch2, sir."})
    c, _ = cad(p)
    said = build(c, steps=[{"action": "sketch", "plane": "right", "shapes": [{"type": "outline", "closed": False,
                                                                              "points": [[-200, 300], [200, 300]]}]},
                           {"action": "rib", "thickness": 6}])
    assert "Step 2 (rib) didn't work" in said


def test_run_makes_no_solidworks_call_while_an_import_is_pending():
    # the simulation's calls already waited for a pending import; every other CAD tool now does too
    calls = []

    def connect():
        calls.append("connect")
        return FakeApp(FakePart())

    c = Cad(connect=connect, desktop_live=lambda: True)
    hold = threading.Event()
    opening = threading.Thread(target=hold.wait, daemon=True)
    opening.start()
    c._opening = opening
    try:
        for name, args in (("cad_status", {}), ("cad_view", {}), ("cad_build", {"action": "undo"}),
                           ("cad_export", {"format": "step"}), ("cad_assembly", {"action": "check"}),
                           ("cad_api", {"calls": []})):
            assert c.run(name, args) == SIM_SW_BUSY, name
        assert calls == []
        assert c.run("cad_lookup", {}) == "SolidWorks' API help isn't set up, sir."  # no SolidWorks needed
    finally:
        hold.set()
        opening.join()
    assert c.run("cad_status", {}) != SIM_SW_BUSY and calls == ["connect"]


def recorded(c):
    steps = []
    c._record = lambda part, step: steps.append(step)
    return steps


def test_delete_records_which_steps_it_dropped_so_gear_info_follows():
    p = hull()
    c, _ = cad(p)
    c._history[p.title] = [("gear", ["Boss-Extrude1"]), ("block", ["Boss-Extrude2"]), ("sketch", ["Sketch5"])]
    steps = recorded(c)
    build(c, action="delete", features=["Boss-Extrude1"])
    assert steps[-1]["dropped"] == [3]  # the gear step, third from the newest
    gear = {"action": "extrude", "shapes": [{"type": "gear", "teeth": 20, "module": 1}]}
    assert c._gears([gear, {"action": "extrude"}, {"action": "sketch"}, steps[-1]]) == []
    assert c._gears([gear, {"action": "extrude"}, {"action": "delete", "dropped": [1]}]) == [(20, 1.0)]


def test_an_undo_that_skips_gone_steps_records_them_and_replays_alike():
    p = hull()
    c, _ = cad(p)
    c._history[p.title] = [("gear", ["Boss-Extrude1"]), ("block", ["Boss-Extrude2"])]
    p.delete_features(["Boss-Extrude2"])  # removed by hand
    steps = recorded(c)
    assert build(c, action="undo") == "Undid the gear, sir."
    assert steps[-1]["dropped"] == [1, 2] and c._history[p.title] == []
    gear = {"action": "extrude", "shapes": [{"type": "gear", "teeth": 20, "module": 1}]}
    assert c._gears([gear, {"action": "extrude"}, steps[-1]]) == []
    assert c._gears([gear, {"action": "extrude"}, {"action": "undo"}]) == [(20, 1.0)]  # an older record: one step


def test_an_undo_that_fails_leaves_the_history_as_it_was():
    p = hull()
    c, _ = cad(p)
    build(c, action="material", name="ABS")
    c._history[p.title].append(("block", ["Gone1"]))  # a step whose features are gone
    before = list(c._history[p.title])
    assert "can't take one off" in build(c, action="undo")
    assert c._history[p.title] == before
