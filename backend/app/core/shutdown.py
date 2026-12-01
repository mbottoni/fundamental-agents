"""
Knowing that the server has been told to stop.

On SIGTERM, Uvicorn takes no new connections and waits for open requests to
finish. The app's own shutdown code runs only after that, which is too late to
tell a request that is just waiting to answer now. Without this, every deploy
would wait for it, with the site down.
"""

import signal
import threading

_stopping = threading.Event()


def is_stopping() -> bool:
    return _stopping.is_set()


def watch_for_stop() -> None:
    """
    Note the stop signal, then pass it on to the handler that was there.

    Call it once the server has set its own handlers, as it has by the time the
    app starts. Only the main thread can set them: elsewhere, as in tests, this
    does nothing.
    """
    _stopping.clear()
    if threading.current_thread() is not threading.main_thread():
        return

    for signum in (signal.SIGTERM, signal.SIGINT):
        previous = signal.getsignal(signum)
        # Anything else is the default, or ignored: replacing it would stop the
        # signal from doing what it does now.
        if not callable(previous):
            continue

        def note(received, frame, previous=previous):
            _stopping.set()
            previous(received, frame)

        signal.signal(signum, note)
