import cbor2
import numpy as np


def _vals(x):
    """Extract float values from a Vector, Quaternion, or array-like as a list."""
    if isinstance(x, (list, tuple)):
        return list(x)
    tolist = getattr(x, 'tolist', None)
    if callable(tolist):
        return list(tolist())
    data = getattr(x, 'data', None)
    if callable(data):
        return list(data())
    return list(x)


class Pose:
    __slots__ = ('_t', '_q')
    CBOR_TAG = 4294980500

    def __new__(cls, t, q=None):
        from .matrix import Vector
        from .quaternion import Quaternion

        if q is None:
            # single 7D vector/table, like Lua Pose:initialize(t)
            arr = np.asarray(t, dtype=float).ravel()
            if arr.size != 7:
                raise ValueError(f"Pose needs 7 values, got {arr.size}")
            t_list = arr[:3].tolist()
            q_list = arr[3:].tolist()
        else:
            # explicit (t, q) form, like Lua Pose:initialize(t, q)
            t_list = np.asarray(t, dtype=float).ravel().tolist()
            q_list = np.asarray(q, dtype=float).ravel().tolist()
            if len(t_list) != 3:
                raise ValueError(f"Pose translation needs 3 values, got {len(t_list)}")
            if len(q_list) != 4:
                raise ValueError(f"Pose rotation needs 4 values, got {len(q_list)}")

        obj = object.__new__(cls)
        object.__setattr__(obj, '_t', Vector(3, t_list))
        object.__setattr__(obj, '_q', Quaternion(q_list))
        return obj

    @classmethod
    def _from_tq(cls, t, q):
        from .matrix import Vector
        from .quaternion import Quaternion
        obj = object.__new__(cls)
        object.__setattr__(obj, '_t', Vector(3, _vals(t)))
        object.__setattr__(obj, '_q', Quaternion(_vals(q)))
        return obj

    # ---- immutability guards ---------------------------------------------
    def __setattr__(self, name, value):
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __delattr__(self, name):
        raise AttributeError(f"{type(self).__name__} is immutable")

    # ---- pickle / cbor ---------------------------------------------------
    def __reduce__(self):
        return (type(self), (self.data(),))

    def __cbor__(self):
        return cbor2.CBORTag(Pose.CBOR_TAG, self.data())

    @staticmethod
    def fromcbor(tag: cbor2.CBORTag):
        if tag.tag == Pose.CBOR_TAG and len(tag.value) == 7:
            return Pose(tag.value)

    # ---- identity / containers -------------------------------------------
    def __repr__(self):
        return f'sim.Pose({self.data()})'

    def __len__(self):
        return 7

    def __iter__(self):
        return iter(self.data())

    def __getitem__(self, i):
        return self.data()[i]

    def __array__(self, dtype=None, copy=None):
        arr = np.asarray(self.data(), dtype=dtype)
        return np.array(arr, copy=True) if copy else arr

    def __eq__(self, other):
        if isinstance(other, Pose):
            return tuple(self.data()) == tuple(other.data())
        return NotImplemented

    def __hash__(self):
        return hash(tuple(self.data()))

    # ---- accessors -------------------------------------------------------
    @property
    def t(self):
        """Translation as a Vector (copy)."""
        from .matrix import Vector
        return Vector(_vals(self._t))

    @property
    def q(self):
        """Rotation as a Quaternion (copy)."""
        from .quaternion import Quaternion
        return Quaternion(_vals(self._q))

    # ---- data / copy -----------------------------------------------------
    def data(self):
        """Return the 7 floats in (tx, ty, tz, qx, qy, qz, qw) order."""
        return self._t.getdata() + self._q.data()

    def getdata(self):
        """Return the 7 floats in (tx, ty, tz, qx, qy, qz, qw) order."""
        return self._t.getdata() + self._q.data()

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
