from jarvis import msgbox


def test_show_uses_an_error_box_with_the_jarvis_title():
    seen = []

    class U:
        def MessageBoxW(self, *a):
            seen.append(a)
            return 1
    msgbox.show("Jarvis could not start: x.", user32=U())
    assert seen == [(None, "Jarvis could not start: x.", "Jarvis", 0x10 | 0x10000)]


def test_show_never_raises():
    class U:
        def MessageBoxW(self, *a):
            raise OSError("no desktop")
    msgbox.show("x", user32=U())  # no exception
