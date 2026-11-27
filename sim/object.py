from copy import copy
from types import SimpleNamespace
from typing import Any, Callable
from typing import TYPE_CHECKING

from . import const as sim
from .propertygroup import PropertyGroup

import cbor2

if TYPE_CHECKING:
    from .functionsproxy import FunctionsProxy


propertyInfo = {}  # cache for property info, by object type

LOCAL_ATTRS = ('_properties', '_handle', '_type', '_callMethod_local')


class Object:
    CBOR_TAG = 4294999999

    _callMethod = None

    def __init__(self, handle: int, *, callMethod: Callable | None = None):
        if isinstance(handle, Object):
            handle = handle.handle
        assert isinstance(handle, int)
        self._properties = None
        self._handle = handle
        self._type = ''
        # Per-instance RPC entry point. Objects returned by a ZMQRemoteAPI
        # client set this to that client's `call` (see ZMQRemoteAPI._tag_hook),
        # so that their properties/methods are routed through it; when the
        # keyword argument is omitted it defaults to the class-wide entry
        # point, exactly as before.
        self._callMethod_local = callMethod if callMethod is not None else Object._callMethod

    def _call(self, handle: int, method: str, *args: Any) -> Any:
        """Invoke `method` through this instance's RPC entry point.

        Falls back to the class-wide `_callMethod` when the instance was created
        before that class attribute was set (e.g. the module-level sim.app /
        sim.scene / sim.self, created at import time).
        """
        fn = getattr(self, '_callMethod_local', None)
        if fn is None:
            fn = Object._callMethod
        if fn is None:
            raise RuntimeError(
                'no RPC entry point configured for this sim.Object; pass '
                'callMethod=... to the constructor or set sim.Object._callMethod')
        return fn(handle, method, *args)

    def __eq__(self, other):
        if not isinstance(other, Object):
            return False
        return self._handle == other._handle

    def __hash__(self):
        return hash((self._type, self._handle))

    def __repr__(self) -> str:
        return f'sim.Object({self.handle})'

    def __cbor__(self):
        return cbor2.CBORTag(Object.CBOR_TAG, self._handle)

    @staticmethod
    def fromcbor(tag: cbor2.CBORTag):
        if tag.tag == Object.CBOR_TAG:
            return Object(tag.value)

    def _setupPropertyGroups(self):
        if self._properties: return

        if self._handle == sim.handle_self:
            self._handle = self._call(self._handle, 'getLongProperty', 'handle')

        handle = self._handle

        self._type = self._call(handle, 'getStringProperty', 'type')

        self._properties = PropertyGroup(self)

        # TODO: add _methods local property

        namespaces = self._call(handle, 'getStringArrayProperty', 'metaInfo.namespaces')
        for ns in namespaces:
            ft = None
            if ns in ('refs', 'origRefs'):
                ft = 22  # sim.propertytype_handlearray
            elif self._type == 'app' and ns == 'namedParam':
                ft = 3  # sim.propertytype_string
            super().__setattr__(ns, PropertyGroup(self, prefix=ns, newPropertyForcedType=ft))

    def __getattr__(self, k: str) -> Any:
        assert isinstance(k, str)

        if k in LOCAL_ATTRS:
            return super().__getattr__(k)

        self._setupPropertyGroups()

        attr = getattr(super(), k, None)
        if attr is not None:
            return attr

        return self._properties.__getattr__(k)

    def __setattr__(self, k: str, v: Any) -> None:
        assert isinstance(k, str)

        if k in LOCAL_ATTRS:
            return super().__setattr__(k, v)

        self._setupPropertyGroups()

        self._properties.__setattr__(k, v)

    def __dir__(self) -> list[str]:
        self._setupPropertyGroups()
        return dir(self._properties)

    @property
    def handle(self) -> int:
        self._setupPropertyGroups()
        return self._handle

    @property
    def type(self) -> int:
        self._setupPropertyGroups()
        return self._type

    def isValid(self) -> bool:
        return self._call(self.handle, 'isValid')

    def getFunctions(self) -> 'FunctionsProxy':
        """
        Returns the script's functions as callables (Python counterpart of Lua's
        `script:getFunctions()`):

            script.getFunctions().someFunction(1, 2)
            script.getFunctions()['someFunction'](1, 2)

        Only available on scripts. The calls reach the script's **Lua** functions:
        `callFunction('@' + name, ...)` uses the engine's leading-'@' direct-call
        form, which bypasses `sysCall_ext` (whose bare names are routed to Python
        for Python-scripted scripts) and works for plain Lua scripts too.
        """
        if self.type != 'script':
            raise TypeError(
                f'getFunctions() is only available on script objects, not on {self.type!r}')
        from .functionsproxy import FunctionsProxy
        return FunctionsProxy(self)

    def getPropertyInfo(
            self,
            pname: str,
            opts: dict[str, Any] | None = None,
    ) -> tuple[int | None, int | None, str | None]:
        if self.type not in propertyInfo:
            propertyInfo[self.type] = {}
        if pname in propertyInfo[self.type]:
            ptype, pflags, descr = propertyInfo[self.type][pname]
        else:
            ptype, pflags, descr = self._call(self.handle, 'getPropertyInfo', pname, opts or {})
            if ptype is not None and (pflags & sim.propertyinfo_removable) == 0:
                # removable properties must not be cached:
                propertyInfo[self.type][pname] = (ptype, pflags, descr)
        return ptype, pflags, descr
