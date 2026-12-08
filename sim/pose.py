import cbor2
import numpy as np


class Pose:
    __slots__ = ('_data',)
    CBOR_TAG = 4294980500

    def __new__(cls, data):
        arr = np.asarray(data, dtype=float).ravel()
        if arr.size != 7:
            raise ValueError(f"Pose needs 7 values, got {arr.size}")
        arr = arr.copy()
        arr.flags.writeable = False
        obj = object.__new__(cls)
        object.__setattr__(obj, '_data', arr)
        return obj

    @classmethod
    def _from_tq(cls, t, q):
        return cls(np.concatenate([
            np.asarray(t, dtype=float).reshape(3),
            np.asarray(q, dtype=float).reshape(4),
        ]))

    # ---- immutability guards ---------------------------------------------
    def __setattr__(self, name, value):
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __delattr__(self, name):
        raise AttributeError(f"{type(self).__name__} is immutable")

    # ---- pickle / cbor ---------------------------------------------------
    def __reduce__(self):
        return (type(self), (self._data.tolist(),))

    def __cbor__(self):
        return cbor2.CBORTag(Pose.CBOR_TAG, self._data.tolist())

    @staticmethod
    def fromcbor(tag: cbor2.CBORTag):
        if tag.tag == Pose.CBOR_TAG and len(tag.value) == 7:
            return Pose(tag.value)

    # ---- identity / containers -------------------------------------------
    def __repr__(self):
        return f'sim.Pose({self._data.tolist()})'

    def __len__(self):
        return 7

    def __iter__(self):
        return iter(self._data.tolist())

    def __getitem__(self, i):
        return self._data[i]

    def __array__(self, dtype=None, copy=None):
        arr = np.asarray(self._data, dtype=dtype)
        return np.array(arr, copy=True) if copy else arr

    def __eq__(self, other):
        if isinstance(other, Pose):
            return tuple(self._data) == tuple(other._data)
        return NotImplemented

    def __hash__(self):
        return hash(tuple(self._data))

    # ---- accessors -------------------------------------------------------
    @property
    def t(self):
        """Translation as a fresh (3,) array — safe to mutate downstream."""
        return self._data[:3].copy()

    @property
    def q(self):
        """Rotation as a fresh Quaternion (immutable)."""
        from .quaternion import Quaternion
        return Quaternion(self._data[3:])

    # ---- data / copy -----------------------------------------------------
    def data(self):
        """Return the 7 floats in (tx, ty, tz, qx, qy, qz, qw) order."""
        return self._data.tolist()

    def copy(self):
        return self

    def tovector(self):
        from .matrix import Vector
        return Vector(self.data())

    # ---- constructors ----------------------------------------------------
    @classmethod
    def fromtransform(cls, m):
        from .quaternion import Quaternion
        m = np.asarray(m, dtype=float).reshape(4, 4)
        return cls._from_tq(m[:3, 3], Quaternion.fromrotation(m[:3, :3]))

    @classmethod
    def random(cls, minPos=(-1.0, -1.0, -1.0), maxPos=(1.0, 1.0, 1.0)):
        from .quaternion import Quaternion
        t = np.empty(3)
        for i in range(3):
            r = np.random.rand()
            t[i] = r * minPos[i] + (1.0 - r) * maxPos[i]
        return cls._from_tq(t, Quaternion.random())

    @classmethod
    def ispose(cls, m):
        return isinstance(m, cls)

    @classmethod
    def topose(cls, v):
        if isinstance(v, cls):
            return v
        if isinstance(v, (list, tuple, np.ndarray)):
            return cls(v)
        raise TypeError(f"cannot convert {type(v).__name__} to Pose")

    # ---- math ------------------------------------------------------------
    def inv(self):
        invq = self.q.inv()
        return type(self)._from_tq(invq @ (-self.t), invq)

    def interp(self, t, p):
        return type(self)._from_tq(
            (1.0 - t) * self.t + t * p.t,
            self.q.slerp(t, p.q),
        )

    def totransform(self):
        m = np.eye(4)
        m[:3, :3] = self.q.torotation()
        m[:3, 3] = self.t
        return m

    # ---- operators -------------------------------------------------------
    def __matmul__(self, other):
        if isinstance(other, Pose):
            new_t = self.q.torotation() @ other.t + self.t          # (3,)
            new_q = self.q @ other.q                                 # Quaternion
            return type(self)._from_tq(new_t, new_q)

        if isinstance(other, (np.ndarray, list, tuple)):
            arr = np.asarray(other, dtype=float)

            # Batched: (3, N), N > 1 → plain ndarray
            if arr.ndim == 2 and arr.shape[0] == 3 and arr.shape[1] > 1:
                return (self.q.torotation() @ arr) + self.t.reshape(3, 1)

            flat = arr.ravel()

            # Single vector → Vector(3, [...])
            if flat.size == 3:
                from .matrix import Vector
                result = self.q.torotation() @ flat + self.t         # (3,)
                return Vector(3, result.tolist())

            # Single pose upcast
            if flat.size == 7:
                return self @ Pose(flat)

            return NotImplemented

        return NotImplemented

    def mul(self, o):
        r = self.__matmul__(o)
        if r is NotImplemented:
            raise TypeError(f"cannot multiply Pose by {type(o).__name__}")
        return r
