"""In-process cache for rendered report figures (PNG bytes).

A PDF rebuild for the same job — author/institution change, or the same
language requested again after another language — previously re-rendered
every Matplotlib figure from scratch. Figures depend only on the job data
and the label language, so they are cached under
(fingerprint, lang, figure-id) and reused across builds. Bounded by entry
count and total bytes so a long-lived process on a 512 MB host cannot grow
without limit; oldest entries evict first.
"""
import hashlib
import threading
from collections import OrderedDict

import numpy as np

_MAX_ENTRIES = 32
_MAX_BYTES = 32 * 1024 * 1024
_cache = OrderedDict()
_bytes = 0
_lock = threading.Lock()


def get(key):
    with _lock:
        png = _cache.get(key)
        if png is not None:
            _cache.move_to_end(key)
        return png


def put(key, png):
    global _bytes
    with _lock:
        old = _cache.pop(key, None)
        if old is not None:
            _bytes -= len(old)
        _cache[key] = png
        _bytes += len(png)
        while len(_cache) > _MAX_ENTRIES or _bytes > _MAX_BYTES:
            _, evicted = _cache.popitem(last=False)
            _bytes -= len(evicted)
    return png


def cached_png(key, make_png):
    """Return cached PNG bytes for key, rendering via make_png() on a miss."""
    png = get(key)
    if png is None:
        png = put(key, make_png())
    return png


def _hash_array(h, arr):
    a = np.asarray(arr)
    h.update(str(a.shape).encode())
    h.update(a.dtype.str.encode())
    h.update(np.ascontiguousarray(a).tobytes())


def fingerprint(cfg, results):
    """Stable fingerprint of everything a job's figures depend on."""
    h = hashlib.sha256()
    h.update(repr(cfg.as_dict()).encode())
    for key in sorted(results):
        df, curves = results[key]
        h.update(key.encode())
        for col in df.columns:
            h.update(str(col).encode())
            values = df[col]
            if values.dtype.kind in "fiu":
                _hash_array(h, values.to_numpy())
            else:
                h.update("\x00".join(map(str, values)).encode())
        for name in sorted(curves):
            h.update(name.encode())
            for fes, best in curves[name]:
                _hash_array(h, fes)
                _hash_array(h, best)
    return h.hexdigest()


def frame_fingerprint(df):
    """Fingerprint for the optional scalability/sensitivity frames."""
    h = hashlib.sha256()
    for col in df.columns:
        h.update(str(col).encode())
        values = df[col]
        if values.dtype.kind in "fiu":
            _hash_array(h, values.to_numpy())
        else:
            h.update("\x00".join(map(str, values)).encode())
    return h.hexdigest()
