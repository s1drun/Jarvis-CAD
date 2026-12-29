"""A STEP of several bodies: never "couldn't read"; joined when they touch, the question when they don't, and the
largest alone when he says so (the 2026-12-18 live check: the rowing boat's hull_v3 STEP held the hull and two
blocks apart from it)."""

import pytest

from jarvis.sim import fc_pure, report
from jarvis.sim.fc_pure import JobSpec
from jarvis.sim.converge import Outcome, RunPoint
from jarvis.sim.study import Ask, FaceRef, Load, Study, parse_study
from jarvis.tools.simulate import TOOL

HULL = {"box_mm": [2400.0, 482.0, 1294.0], "volume_mm3": 16.2e6, "touches": False}
BLOCK = {"box_mm": [100.0, 30.0, 350.0], "volume_mm3": 1.05e6, "touches": False}


def bodies_failure(*bodies, touching=False):
    return {"ok": False, "error": "bodies", "message": "3 bodies", "bodies": list(bodies), "touching": touching}


def test_three_bodies_apart_are_a_question_not_an_unreadable_step():
    text = report.failure("failed", "hull_v3", bodies_failure(HULL, BLOCK, BLOCK))
    assert text == ("The hull v3 is 3 separate bodies that don't touch: the biggest is 2400 × 482 × 1294 mm, "
                    "the others 100 × 30 × 350 mm. Shall I test the biggest one alone, or will you join them first?")
    assert "couldn't read" not in text and "number" not in text


def test_two_bodies_and_different_sizes_are_said_as_they_are():
    other = {"box_mm": [50.0, 20.0, 10.0], "volume_mm3": 1e4, "touches": False}
    assert "the other 100 × 30 × 350 mm." in report.failure("failed", "bracket", bodies_failure(HULL, BLOCK))
    text = report.failure("failed", "bracket", bodies_failure(HULL, BLOCK, other))
    assert "the others 100 × 30 × 350 mm and 50 × 20 × 10 mm." in text


def test_bodies_that_touch_only_at_an_edge_say_why_they_are_not_joined():
    a = dict(HULL, touches=True)
    b = dict(BLOCK, touches=True)
    text = report.failure("failed", "bracket", bodies_failure(a, b, touching=True))
    assert text.startswith("The bracket is 2 bodies that touch only along an edge or at a point, so I can't join "
                           "them: the biggest is 2400 × 482 × 1294 mm")
    assert text.endswith("Shall I test the biggest one alone, or will you join them first?")


def test_some_bodies_touching_and_one_apart_is_said_so():
    text = report.failure("failed", "bracket", bodies_failure(dict(HULL, touches=True), dict(BLOCK, touches=True),
                                                             BLOCK))
    assert text.startswith("The bracket is 3 bodies and not all of them touch: the biggest is")


def test_a_bodies_failure_without_sizes_still_asks():
    text = report.failure("failed", "bracket", {"ok": False, "error": "bodies"})
    assert "separate bodies" in text and "couldn't read" not in text


def test_body_largest_is_parsed_and_goes_into_the_job():
    args = {"kind": "strength", "supports": [{"face": "bottom"}], "loads": [{"face": "top", "force_n": 50}]}
    assert parse_study(args).body is None
    assert parse_study({**args, "body": "largest"}).body == "largest"
    assert parse_study({**args, "body": "null"}).body is None
    with pytest.raises(Ask):
        parse_study({**args, "body": "the hull"})
    assert fc_pure.JobSpec(analysis="static", step="p", frame="sw", material={}).body is None


def test_the_tool_offers_body_largest():
    body = TOOL["input_schema"]["properties"]["body"]
    assert {"type": "string", "enum": ["largest"]} in body["anyOf"]
    assert "body" in TOOL["description"]


def _study():
    return Study("strength", part="hull_v3", supports=(FaceRef("bottom", None, None),),
                 loads=(Load(FaceRef("top", None, None), force_n=50.0, direction="down", direction_said=True),),
                 material="pla")


def _outcome(last):
    return Outcome(True, 1.0, False, [RunPoint(4.0, 1000, 1.0, None, False, None, last)], "", last)


def test_the_report_says_bodies_were_joined_or_left_out():
    joined = report.report_text(None, _study(), _outcome({"fused": 2}), [], "26.3.0", None)
    assert "- the STEP held 2 bodies that touch; they were joined and tested as one" in joined
    largest = report.report_text(None, _study(), _outcome({"body": "largest", "bodies_total": 3}), [], "26.3.0", None)
    assert "- only the largest of its 3 bodies was tested, as asked; the others were left out" in largest
    plain = report.report_text(None, _study(), _outcome({}), [], "26.3.0", None)
    assert "bodies" not in plain


def test_the_tool_asks_about_bodies_apart_and_passes_body_largest_to_the_job(tmp_path):
    from test_sim_tool import make_sim_capturing_jobs, strength_args, wait_done

    failed = {"ok": False, "schema": 1, "freecad_version": "26.3.0", "error": "bodies", "message": "3 bodies",
              "bodies": [HULL, BLOCK, BLOCK], "touching": False}
    sim, jobs = make_sim_capturing_jobs(tmp_path / "a", [failed])
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert said[0].startswith("The Bracket is 3 separate bodies that don't touch: the biggest is 2400 × 482 × 1294 mm")
    assert jobs[0].body is None
    sim, jobs = make_sim_capturing_jobs(tmp_path / "b", [])
    sim.run(strength_args(material="pla", body="largest"))
    wait_done(sim)
    assert jobs[0].body == "largest"


# --- which bodies are tested (fc_pure, decided once per study) ---------------------------------------------------

def gaps_of(n, touching_pairs, apart=50.0):
    g = [[0.0 if i == j else apart for j in range(n)] for i in range(n)]
    for i, j in touching_pairs:
        g[i][j] = g[j][i] = 0.0
    return g


def test_bodies_that_all_touch_are_one_group():
    assert fc_pure.pick_bodies(gaps_of(3, [(0, 1), (1, 2)]), [1.0, 1.0, 1.0], None) == ("all", [0, 1, 2])


def test_largest_takes_the_largest_touching_group_not_the_largest_fragment():
    # 0 and 1 touch (20000 + 12000 mm³); 2 is apart and the biggest single body (28000 mm³)
    volumes = [20000.0, 12000.0, 28000.0]
    assert fc_pure.pick_bodies(gaps_of(3, [(0, 1)]), volumes, "largest") == ("largest", [0, 1])
    assert fc_pure.pick_bodies(gaps_of(3, [(0, 1)]), [5000.0, 5000.0, 28000.0], "largest") == ("largest", [2])
    assert fc_pure.pick_bodies(gaps_of(3, [(0, 1)]), volumes, None) == ("ask", [])


def test_touching_means_the_same_gap_for_the_question_and_the_join():
    g = gaps_of(2, [])
    g[0][1] = g[1][0] = fc_pure.TOUCH_MM
    assert fc_pure.pick_bodies(g, [1.0, 1.0], None) == ("all", [0, 1])
    g[0][1] = g[1][0] = fc_pure.TOUCH_MM * 1.1
    assert fc_pure.pick_bodies(g, [1.0, 1.0], None) == ("ask", [])


def test_the_pairwise_gaps_are_measured_once_per_study(tmp_path):
    calls = []

    def measure():
        calls.append(1)
        return gaps_of(2, [(0, 1)])

    first = fc_pure.body_gaps(tmp_path, 2, "1234", measure)
    again = fc_pure.body_gaps(tmp_path, 2, "1234", measure)
    assert first == again == gaps_of(2, [(0, 1)]) and len(calls) == 1
    fc_pure.clear_old_outputs(tmp_path, JobSpec("static", "part.step", "sw", {}))  # a later run keeps it
    fc_pure.body_gaps(tmp_path, 2, "1234", measure)
    assert len(calls) == 1
    fc_pure.body_gaps(tmp_path, 2, "9999", measure)  # another STEP: measured again
    assert len(calls) == 2
    (tmp_path / fc_pure.BODIES_FILE).write_text("not json", encoding="utf-8")
    assert fc_pure.body_gaps(tmp_path, 2, "9999", measure) == gaps_of(2, [(0, 1)]) and len(calls) == 3


# --- what is said about it -----------------------------------------------------------------------------------------

def finding(**kw):
    from jarvis.sim.materials import MATERIALS
    base = dict(part="hull_v3", kind="strength", held="Fixed at the bottom", loaded="50 N down on the top face",
                material=MATERIALS["pla"], value=0.5, stress_mpa=0.5, disp_mm=0.3, mesh_mm=50.0, wall_mm=6.0)
    base.update(kw)
    return report.Finding(**base)


@pytest.mark.parametrize("last, said", [
    ({"fused": 2}, "Its 2 touching bodies were joined and tested as one."),
    ({"body": "largest", "bodies_total": 3}, "I tested only the biggest of its 3 bodies, as asked."),
    ({"body": "largest", "bodies_total": 3, "fused": 2},
     "I tested its biggest group of touching bodies (2 of its 3) joined as one, as asked."),
])
def test_the_spoken_result_says_how_the_bodies_were_taken(last, said):
    note = report.bodies_note(last)
    assert note == said
    text = report.spoken(finding(bodies=note))
    assert said in text and text.index("safety factor") < text.index(said) < text.index("Assuming solid")
    assert report.bodies_note({}) == ""


def test_the_report_says_the_largest_group_was_joined():
    study = Study("strength", part="hull_v3", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=50.0, direction="down", direction_said=True),))
    last = {"body": "largest", "bodies_total": 3, "fused": 2}
    runs = [RunPoint(50.0, 1000, 0.5, 0.3, False, None, last), RunPoint(35.0, 3000, 0.5, 0.3, False, None, last)]
    text = report.report_text(finding(bodies=report.bodies_note(last)), study, Outcome(True, 0.5, False, runs, "", last),
                              [], "26.3.0", "26.3.0")
    assert ("- only the largest group of touching bodies (2 of its 3) was tested, joined as one, as asked; the others "
            "were left out") in text
    assert "only the largest of its 3 bodies" not in text and "the STEP held 2 bodies that touch" not in text


def test_the_announced_result_says_the_bodies_were_joined(tmp_path):
    from test_sim_tool import make_sim, res, strength_args, wait_done
    rows = [res(4.0, 17.2, 0.29, body="largest", bodies_total=3, fused=2),
            res(2.8, 18.0, 0.30, body="largest", bodies_total=3, fused=2)]
    sim, said = make_sim(tmp_path, results=rows), []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla", body="largest"))
    wait_done(sim)
    assert "I tested its biggest group of touching bodies (2 of its 3) joined as one, as asked." in said[0]


# --- a join that is not one valid solid (post-final review minor 4), with fake FreeCAD shapes -------------------

class FakeBox:
    def __init__(self, x, y, z):
        self.XLength, self.YLength, self.ZLength = x, y, z


class FakeSolid:
    def __init__(self, volume, join_valid=True, join_solids=1):
        self.Volume, self.BoundBox = volume, FakeBox(100.0, 10.0, 20.0)
        self.join_valid, self.join_solids, self.fused_with = join_valid, join_solids, None

    def distToShape(self, other):  # noqa: N802 - FreeCAD's name
        return (0.0, [], [])  # they touch

    def fuse(self, others, fuzzy):
        self.fused_with = (others, fuzzy)
        return FakeJoin(self.join_valid, self.join_solids)


class FakeJoin:
    def __init__(self, valid, solids):
        self.valid, self.Solids = valid, [object()] * solids

    def removeSplitter(self):  # noqa: N802
        return self

    def isValid(self):  # noqa: N802
        return self.valid


def fake_shape(*solids):
    return type("Shape", (), {"Solids": list(solids)})()


def test_a_join_that_is_one_valid_solid_is_tested_with_the_touching_tolerance_as_its_fuzzy_value(tmp_path):
    from jarvis.sim import fc_job
    a, b = FakeSolid(20000.0), FakeSolid(4000.0)
    joined, how = fc_job.one_body(fake_shape(a, b), "sw", None, tmp_path, "k")
    assert isinstance(joined, FakeJoin) and how == {"fused": 2} and a.fused_with == ([b], fc_pure.TOUCH_MM)


def test_a_join_that_is_not_a_valid_solid_is_the_bodies_question_never_a_number(tmp_path):
    from jarvis.sim import fc_job
    a, b = FakeSolid(20000.0, join_valid=False), FakeSolid(4000.0)
    with pytest.raises(fc_job.Failure) as e:
        fc_job.one_body(fake_shape(a, b), "sw", None, tmp_path / "ask", "k")
    assert e.value.error == "bodies" and e.value.extra["touching"] is True
    alone, how = fc_job.one_body(fake_shape(a, b), "sw", "largest", tmp_path / "largest", "k")
    assert alone is a and how == {"body": "largest", "bodies_total": 2}  # he asked: the biggest body alone
    two = FakeSolid(20000.0, join_solids=2)  # the join fell apart into two solids (an edge-only touch)
    with pytest.raises(fc_job.Failure):
        fc_job.one_body(fake_shape(two, FakeSolid(4000.0)), "sw", None, tmp_path / "two", "k")
