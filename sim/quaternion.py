import cbor2
import numpy as np


# ---------------------------------------------------------------------------
# Helpers — quaternion in (x, y, z, w) layout, matching Eigen's storage.
# ---------------------------------------------------------------------------

def _qmul(a, b):
    x1, y1, z1, w1 = a[0], a[1], a[2], a[3]
    x2, y2, z2, w2 = b[0], b[1], b[2], b[3]
    return np.array([
        w1*x2 + x1*w2 + y1*z2 - z1*y2,
        w1*y2 - x1*z2 + y1*w2 + z1*x2,
        w1*z2 + x1*y2 - y1*x2 + z1*w2,
        w1*w2 - x1*x2 - y1*y2 - z1*z2,
    ], dtype=float)


def _q_to_rotmat(q):
    x, y, z, w = q[0], q[1], q[2], q[3]
    return np.array([
        [1 - 2*(y*y + z*z), 2*(x*y - z*w),     2*(x*z + y*w)],
        [2*(x*y + z*w),     1 - 2*(x*x + z*z), 2*(y*z - x*w)],
        [2*(x*z - y*w),     2*(y*z + x*w),     1 - 2*(x*x + y*y)],
    ], dtype=float)


def _axis_quat(axis, angle):
    """Quaternion for a rotation of `angle` around the X/Y/Z axis."""
    s, c = np.sin(angle * 0.5), np.cos(angle * 0.5)
    if axis == 0:
        return np.array([s, 0.0, 0.0, c])
    if axis == 1:
        return np.array([0.0, s, 0.0, c])
    return np.array([0.0, 0.0, s, c])

# ---------------------------------------------------------------------------


class Quaternion:
    __slots__ = ('_data',)                      # no __dict__ ⇒ no new attrs
    CBOR_TAG = 4294980000

    def __new__(cls, data):
        arr = np.asarray(data, dtype=float).ravel()
        if arr.size != 4:
            raise ValueError(f"Quaternion needs 4 values, got {arr.size}")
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
        return cbor2.CBORTag(Quaternion.CBOR_TAG, self._data.tolist())

    @staticmethod
    def fromcbor(tag: cbor2.CBORTag):
        if tag.tag == Quaternion.CBOR_TAG and len(tag.value) == 4:
            return Quaternion(tag.value)

    # ---- identity / containers -------------------------------------------
    def __repr__(self):
        return f'sim.Quaternion({self._data.tolist()})'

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
        if isinstance(other, Quaternion):
            return tuple(self._data) == tuple(other._data)
        return NotImplemented

    def __hash__(self):
        return hash(tuple(self._data))

    # ---- data / copy -----------------------------------------------------
    def data(self):
        """Return the 4 floats in (qx, qy, qz, qw) order."""
        return self._data.tolist()

    def getdata(self):
        """Return the 4 floats in (qx, qy, qz, qw) order."""
        return self._data.tolist()

    def copy(self):
        # Immutable ⇒ identity copy is safe and idiomatic.
        return self

    def tovector(self):
        from .matrix import Vector
        return Vector(self.data())

    # ---- constructors ----------------------------------------------------
    @classmethod
    def fromaxisangle(cls, axis, angle):
        axis = np.asarray(axis, dtype=float).reshape(3)
        n = np.linalg.norm(axis)
        if n < 1e-12:
            return cls([0.0, 0.0, 0.0, 1.0])
        axis = axis / n
        s = np.sin(angle * 0.5)
        return cls([axis[0]*s, axis[1]*s, axis[2]*s, np.cos(angle * 0.5)])

    @classmethod
    def fromeuler(cls, euler):
        a, b, g = np.asarray(euler, dtype=float).reshape(3)
        return cls(_qmul(_qmul(_axis_quat(0, a), _axis_quat(1, b)),
                         _axis_quat(2, g)))

    @classmethod
    def fromypr(cls, ypr):
        y, p, r = np.asarray(ypr, dtype=float).reshape(3)
        return cls(_qmul(_qmul(_axis_quat(2, y), _axis_quat(1, p)),
                         _axis_quat(0, r)))

    @classmethod
    def fromrotation(cls, r):
        r = np.asarray(r, dtype=float).reshape(3, 3)
        t = np.trace(r)
        if t > 0.0:
            s = np.sqrt(t + 1.0) * 2.0
            w = 0.25 * s
            x = (r[2, 1] - r[1, 2]) / s
            y = (r[0, 2] - r[2, 0]) / s
            z = (r[1, 0] - r[0, 1]) / s
        elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
            s = np.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2.0
            w = (r[2, 1] - r[1, 2]) / s
            x = 0.25 * s
            y = (r[0, 1] + r[1, 0]) / s
            z = (r[0, 2] + r[2, 0]) / s
        elif r[1, 1] > r[2, 2]:
            s = np.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2.0
            w = (r[0, 2] - r[2, 0]) / s
            x = (r[0, 1] + r[1, 0]) / s
            y = 0.25 * s
            z = (r[1, 2] + r[2, 1]) / s
        else:
            s = np.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2.0
            w = (r[1, 0] - r[0, 1]) / s
            x = (r[0, 2] + r[2, 0]) / s
            y = (r[1, 2] + r[2, 1]) / s
            z = 0.25 * s
        return cls([x, y, z, w])

    @classmethod
    def fromtwovectors(cls, v1, v2):
        v1 = np.asarray(v1, dtype=float).reshape(3)
        v2 = np.asarray(v2, dtype=float).reshape(3)
        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
        if n1 < 1e-12 or n2 < 1e-12:
            return cls([0.0, 0.0, 0.0, 1.0])
        a, b = v1 / n1, v2 / n2
        c = float(np.dot(a, b))
        axis = np.cross(a, b)
        n = np.linalg.norm(axis)
        if n < 1e-12:
            if c > 0.0:
                return cls([0.0, 0.0, 0.0, 1.0])            # parallel
            perp = np.cross(a, [1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 \
                   else np.cross(a, [0.0, 1.0, 0.0])
            perp /= np.linalg.norm(perp)
            return cls([perp[0], perp[1], perp[2], 0.0])   # antiparallel, 180°
        # q.xyz = axis / sqrt(2(1+c)),  q.w = sqrt((1+c)/2)
        denom = np.sqrt(2.0 * (1.0 + c))
        return cls([axis[0]/denom, axis[1]/denom, axis[2]/denom, np.sqrt((1.0 + c) * 0.5)])

    @classmethod
    def random(cls):
        q = np.random.randn(4)
        return cls(q / np.linalg.norm(q))

    @classmethod
    def toquaternion(cls, v):
        if isinstance(v, cls):
            return v
        if isinstance(v, (list, tuple, np.ndarray)) and len(v) == 4:
            return cls(v)
        raise TypeError(f"cannot convert {type(v).__name__} to Quaternion")

    # ---- math ------------------------------------------------------------
    def inv(self):
        d = self._data
        n2 = float(np.dot(d, d))
        return type(self)(np.concatenate([-d[:3], [d[3]]]) / n2)

    def slerp(self, t, q2):
        q1, q2 = self._data, q2._data
        dot = float(np.dot(q1, q2))
        if dot < 0.0:
            q2, dot = -q2, -dot
        if dot > 0.9995:
            q = q1 + t * (q2 - q1)
            return type(self)(q / np.linalg.norm(q))
        th0 = np.arccos(np.clip(dot, -1.0, 1.0))
        th = th0 * t
        return type(self)(np.sin(th0 - th) / np.sin(th0) * q1
                        + np.sin(th)       / np.sin(th0) * q2)

    def axisangle(self, q2):
        axis, angle = (self.inv() @ q2).toaxisangle()
        return self @ axis, angle

    # ---- conversions -----------------------------------------------------
    def toaxisangle(self):
        n = float(np.linalg.norm(self._data[:3]))
        if n < 1e-12:
            return np.array([1.0, 0.0, 0.0]), 0.0
        return self._data[:3] / n, float(2.0 * np.arctan2(n, self._data[3]))

    def torotation(self):
        return _q_to_rotmat(self._data)

    def toeuler(self):
        """Intrinsic X-Y-Z. Inverse of `fromeuler`."""
        R = _q_to_rotmat(self)
        s = float(np.clip(R[0, 2], -1.0, 1.0))
        b = np.arcsin(s)
        if abs(s) < 1.0 - 1e-10:
            a = np.arctan2(-R[1, 2], R[2, 2])
            g = np.arctan2(-R[0, 1], R[0, 0])
        else:
            g = 0.0
            a = np.arctan2(R[1, 0] if s > 0 else -R[1, 0], R[1, 1])
        return np.array([a, b, g])

    def toypr(self):
        """Intrinsic Z-Y-X (yaw, pitch, roll). Inverse of `fromypr`."""
        R = _q_to_rotmat(self)
        s = float(np.clip(-R[2, 0], -1.0, 1.0))
        p = np.arcsin(s)
        if abs(s) < 1.0 - 1e-10:
            y = np.arctan2(R[1, 0], R[0, 0])
            r = np.arctan2(R[2, 1], R[2, 2])
        else:
            r = 0.0
            y = np.arctan2(R[0, 1] if s > 0 else -R[0, 1], R[1, 1])
        return np.array([y, p, r])

    # ---- operators -------------------------------------------------------
    def __matmul__(self, other):
        if isinstance(other, Quaternion):
            return type(self)(_qmul(self._data, other._data))

        if isinstance(other, (np.ndarray, list, tuple)):
            arr = np.asarray(other, dtype=float)

            # Batched: (3, N) with N > 1 — return a plain ndarray.
            if arr.ndim == 2 and arr.shape[0] == 3 and arr.shape[1] > 1:
                return _q_to_rotmat(self._data) @ arr

            # Single vector: (3,), (3, 1), list[3], Vector  →  Vector(3, [...])
            flat = arr.ravel()
            if flat.size == 3:
                from .matrix import Vector
                result = _q_to_rotmat(self._data) @ flat
                return Vector(3, result.tolist())

            return NotImplemented

        return NotImplemented

    def mul(self, o):
        r = self.__matmul__(o)
        if r is NotImplemented:
            raise TypeError(f"cannot multiply Quaternion by {type(o).__name__}")
        return r
    # No __imatmul__, no imul(): `q @= q2` → `q = q @ q2` automatically.
