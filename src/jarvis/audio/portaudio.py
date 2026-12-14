"""One lock for PortAudio's global state: sd.play / sd.stop (speech, chimes) and the microphone's PortAudio restart.

sd.play stops the last stream, opens and starts a new one, then remembers it; a restart frees every stream. Either
must run whole, never interleaved, or a freed stream is started. Held only for the call itself (sd.play returns at
once), never while sound plays.

Lock order: MicStream._open_lock, then LOCK. Whoever holds LOCK takes no other lock (sounddevice takes none of
ours), and MicStream._lock (the subscribers) is never held together with LOCK: no cycle, no deadlock.
"""

from __future__ import annotations

import threading

LOCK = threading.Lock()
