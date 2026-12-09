import cbor2
import numpy as np


class Color:
    __slots__ = ('_data',)                      # no __dict__ ⇒ no new attrs
    CBOR_TAG = 4294970000

    def __new__(cls, data):
        data = list(data)
        if len(data) == 3:
            data.append(1.0)
        arr = np.asarray(data, dtype=float).ravel()
        if arr.size != 4:
            raise ValueError(f"Color needs 4 values, got {arr.size}")

        arr = arr.copy()                        # own the buffer
        arr.flags.writeable = False             # freeze in place
        obj = object.__new__(cls)
        object.__setattr__(obj, '_data', arr)
        return obj
        # NB: __init__ is not defined. object.__init__ is a no-op and Python
        # tolerates the extra `data` arg because __new__ is overridden.

    # ---- immutability guards ---------------------------------------------
    def __setattr__(self, name, value):
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __delattr__(self, name):
        raise AttributeError(f"{type(self).__name__} is immutable")

    # ---- pickle / cbor ---------------------------------------------------
    def __reduce__(self):
        return (type(self), (self._data.tolist(),))

    def __cbor__(self):
        rgba = np.clip(np.asarray(self._data.ravel(order='C'), dtype=float), 0.0, 1.0)
        r, g, b, a = (np.rint(rgba * 255.0)).astype(np.uint8).tolist()
        return cbor2.CBORTag(Color.CBOR_TAG, bytes((r, g, b, a)))

    @staticmethod
    def fromcbor(tag: cbor2.CBORTag):
        if tag.tag != Color.CBOR_TAG:
            return None
        value = tag.value
        if isinstance(value, (bytes, bytearray)) and len(value) >= 3:
            # Lua's RGBA8 payload (4 bytes incl. alpha)
            return np.asarray([c / 255.0 for c in value[:3]], dtype=float).view(Color)
        if isinstance(value, str) and len(value) >= 3:
            # a text-decoded byte string (should cbor2 ever hand us one)
            return np.asarray([ord(c) / 255.0 for c in value[:3]],
                              dtype=float).view(Color)
        # older peers may send a list of (3 or 4) floats
        return np.asarray(list(value)[:3], dtype=float).view(Color)

    # ---- identity / containers -------------------------------------------
    def __repr__(self):
        return f'sim.Color({self._data.tolist()})'

    def __len__(self):
        return 4

    def __iter__(self):
        return iter(self._data.tolist())

    def __getitem__(self, i):
        return self._data[i]

    def __array__(self, dtype=None, copy=None):
        # Returns a read-only view; callers needing a mutable array copy.
        arr = np.asarray(self._data, dtype=dtype)
        return np.array(arr, copy=True) if copy else arr

    def __eq__(self, other):
        if isinstance(other, Color):
            return tuple(self._data) == tuple(other._data)
        return NotImplemented

    def __hash__(self):
        return hash(tuple(self._data))

    # ---- data / copy -----------------------------------------------------
    def data(self):
        return self._data.tolist()

    def copy(self):
        # Immutable ⇒ identity copy is safe and idiomatic.
        return self

    def tovector(self):
        from .matrix import Vector
        return Vector(self.data())
