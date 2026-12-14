"""Generate test audio with Kokoro. Run once: python tests/fixtures/make_fixtures.py"""

from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro import KPipeline
from scipy.signal import resample_poly

HERE = Path(__file__).parent

CLIPS = {"whats_the_weather.wav": "What's the weather like today?", "hey_jarvis.wav": "Hey Jarvis!"}


def main() -> None:
    pipeline = KPipeline(lang_code="b", device="cpu")
    for name, text in CLIPS.items():
        audio = np.concatenate([np.asarray(a, dtype=np.float32) for _, _, a in pipeline(text, voice="bm_daniel")])
        audio16k = resample_poly(audio, 2, 3)  # 24 kHz -> 16 kHz
        sf.write(HERE / name, (np.clip(audio16k, -1, 1) * 32767).astype(np.int16), 16_000, subtype="PCM_16")
        print("wrote", name, f"{len(audio16k) / 16_000:.1f}s")


if __name__ == "__main__":
    main()
