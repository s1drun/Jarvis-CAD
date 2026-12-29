import json
import subprocess

import pytest
from fake_cad import FakeApp, FakePart
from fake_sim import fake_fc_popen, result


def test_fake_popen_writes_each_scripted_result_in_turn(tmp_path):
    seen = []
    popen = fake_fc_popen([result(2.0, 1000, max_stress_mpa=10.0), None, "hang"], seen)
    p1 = popen(["fc"], cwd=str(tmp_path))
    assert p1.wait() == 0
    assert json.loads((tmp_path / "result.json").read_text())["max_stress_mpa"] == 10.0
    (tmp_path / "result.json").unlink()
    assert popen(["fc"], cwd=str(tmp_path)).wait() == 3 and not (tmp_path / "result.json").exists()
    p3 = popen(["fc"], cwd=str(tmp_path))
    with pytest.raises(subprocess.TimeoutExpired):
        p3.wait(timeout=0.01)
    p3.kill()
    assert p3.wait() is not None
    assert [argv for argv, _ in seen] == [["fc"]] * 3


def test_fake_popen_writes_the_picture_the_job_names(tmp_path):
    (tmp_path / "job.json").write_text('{"schema": 1, "picture": "p.png"}', encoding="utf-8")
    fake_fc_popen([result(2.0, 1000)], [])(["fc"], cwd=str(tmp_path)).wait()
    assert (tmp_path / "p.png").stat().st_size > 0


def test_fake_popen_writes_the_picture_the_result_names(tmp_path):
    fake_fc_popen([result(2.0, 1000, picture="q.png")], [])(["fc"], cwd=str(tmp_path)).wait()
    assert (tmp_path / "q.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_fake_popen_refuses_a_start_nobody_scripted(tmp_path):
    with pytest.raises(AssertionError):
        fake_fc_popen([], [])(["fc"], cwd=str(tmp_path))


def test_fake_app_finds_open_documents_and_their_unsaved_state():
    app = FakeApp()
    part = FakePart(title="Plate.SLDPRT", material="PLA")
    app.docs["Plate.SLDPRT"] = part
    app.dirty.add("Plate.SLDPRT")
    assert app.document("plate.sldprt") is part and app.document("x") is None
    assert app.unsaved_titles() == ["Plate.SLDPRT"]
