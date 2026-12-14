import numpy as np

from jarvis.audio import sounds


def test_tones_are_short_float32():
    for make in (sounds.chime_wave, sounds.error_wave):
        wave = make()
        assert wave.dtype == np.float32
        assert len(wave) / sounds.SAMPLE_RATE <= 0.2
        assert np.abs(wave).max() <= 1.0


def test_reminder_tone_is_its_own_sound():
    wave = sounds.reminder_wave()
    assert wave.dtype == np.float32 and np.abs(wave).max() <= 1.0
    assert 0.3 <= len(wave) / sounds.SAMPLE_RATE <= 1.0  # longer than the wake chime: it has to be noticed
    assert len(wave) != len(sounds.chime_wave())
