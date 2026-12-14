import pytest

from jarvis.cad.fasteners import (COARSE_PITCH, ThreadSize, along_axis, nearest_face, printed_thread_advice,
                                  solidworks_size, thread_fits, thread_size, thread_start)
from jarvis.cad.geometry import CadError, FaceInfo


def test_coarse_pitches():
    assert COARSE_PITCH["M8"] == 1.25 and COARSE_PITCH["M2.5"] == 0.45 and COARSE_PITCH["M24"] == 3.0


def test_thread_sizes_by_name_and_diameter():
    assert thread_size("M8") == ThreadSize("M8", 8.0, 1.25)
    assert thread_size("m8 x 1") == ThreadSize("M8x1", 8.0, 1.0)
    assert thread_size("M2.5") == ThreadSize("M2.5", 2.5, 0.45)
    assert thread_size(diameter=7.9) == ThreadSize("M8", 8.0, 1.25)
    assert thread_size(diameter=9.0, pitch=1.0) == ThreadSize("M9x1", 9.0, 1.0)
    assert thread_size("M10", pitch=1.25) == ThreadSize("M10x1.25", 10.0, 1.25)


def test_unknown_thread_sizes_are_refused():
    with pytest.raises(CadError, match="M2 to M24"):
        thread_size("M7")
    with pytest.raises(CadError, match="M2 to M24"):
        thread_size("UNC 1/4")
    with pytest.raises(CadError, match="What pitch"):
        thread_size(diameter=9.0)
    with pytest.raises(CadError, match="thread size or a diameter"):
        thread_size()
    with pytest.raises(CadError, match="pitch"):
        thread_size("M8", pitch=0)


def test_small_printed_threads_get_advice():
    assert printed_thread_advice(thread_size("M6"), inside=True) is None
    assert printed_thread_advice(thread_size("M8"), inside=False) is None
    assert printed_thread_advice(thread_size("M4"), inside=True) == (
        "Printed M4 threads come out rough, sir: I'd make a 3.3 mm hole to tap by hand, or a hole for a heat-set "
        "insert. Say thread it anyway and I'll model the thread.")
    assert printed_thread_advice(thread_size("M5"), inside=False) == (
        "A printed M5 thread comes out rough, sir: a metal M5 screw is far stronger. Say thread it anyway and "
        "I'll model it.")
    assert "tap by hand" not in printed_thread_advice(thread_size("M2.5"), inside=True)  # no tap-drill size known


# --- where a thread goes (2026-12-09) -------------------------------------------------------------------------------
def rnd(dia, inward, y0=0.0, y1=30.0, span=360.0, x=0.0):
    """A round face along Y of `dia` mm from y0 to y1 mm, centred on x mm."""
    r = dia / 2000
    return FaceInfo(handle=object(), planar=False, normal=None, box_min=(x / 1000 - r, y0 / 1000, -r),
                    box_max=(x / 1000 + r, y1 / 1000, r), cyl_origin=(x / 1000, 0.0, 0.0), cyl_axis=(0.0, 1.0, 0.0),
                    cyl_radius=r, cyl_inward=inward, cyl_span_deg=span)


def test_a_thread_fits_a_shank_of_its_size_or_a_hole_between_minor_and_nominal():
    shank, hole, big = rnd(8.0, False), rnd(6.8, True), rnd(12.0, False)
    assert thread_fits([shank, hole, big], thread_size("M8")) == [(shank, False), (hole, True)]
    assert thread_fits([rnd(7.6, False)], thread_size("M8"))  # within 0.5 mm
    assert thread_fits([rnd(7.4, False)], thread_size("M8")) == []
    assert thread_fits([rnd(6.0, True)], thread_size("M8")) == []  # smaller than the thread's minor diameter
    assert thread_fits([rnd(8.0, False, span=90.0)], thread_size("M8")) == []  # a fillet, not a shank


def test_the_nearest_face_and_the_free_end():
    a, b = rnd(8.0, False, x=0), rnd(8.0, False, x=50)
    assert nearest_face([(a, False), (b, False)], (0.049, 0.01, 0.0)) == (b, False)
    # a bolt: head from 0 to 5 mm, shank to 35 mm; the free end is the one far from the part's middle
    assert thread_start([(0.0, 0.005, 0.0), (0.0, 0.035, 0.0)], (0.0, 1.0, 0.0), (0.0, 0.0175, 0.0), None) == 1
    # a hole through a plate: both ends as far; the one up the axis
    assert thread_start([(0.0, 0.0, 0.0), (0.0, 0.01, 0.0)], (0.0, 1.0, 0.0), (0.0, 0.005, 0.0), None) == 1
    assert thread_start([(0.0, 0.0, 0.0), (0.0, 0.01, 0.0)], (0.0, 1.0, 0.0), (0.0, 0.005, 0.0),
                        (0.0, -0.002, 0.0)) == 0
    assert along_axis(rnd(8.0, False, 5, 35)) == pytest.approx(0.03)


def test_solidworks_size_names():
    assert solidworks_size(thread_size("M8")) == "M8x1.25"
    assert solidworks_size(thread_size("M6")) == "M6x1.0"
    assert solidworks_size(thread_size("M2.5")) == "M2.5x0.45"
    assert solidworks_size(thread_size("M10x1")) == "M10x1.0"

