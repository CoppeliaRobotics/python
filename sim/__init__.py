import importlib.metadata
import re
import sys


def _check_python_version() -> None:
    if sys.version_info < (3, 12):
        raise ImportError(
            'The CoppeliaSim Python API requires Python 3.12 or newer '
            f'(running Python {sys.version.split()[0]} at {sys.executable}).\n'
            'Please use a Python 3.12+ interpreter.'
        )


def _check_cbor2_version() -> None:
    try:
        import cbor2
    except ImportError as exc:
        raise ImportError(
            'The CoppeliaSim Python API requires cbor2 >= 6.0.0, but cbor2 is not installed.\n'
            'Install it with: python3 -m pip install "cbor2>=6.0.0"'
        ) from exc

    try:
        version = importlib.metadata.version('cbor2')
    except importlib.metadata.PackageNotFoundError:
        version = 'unknown'

    match = re.match(r'(\d+)\.(\d+)', version)
    if match is not None and (int(match.group(1)), int(match.group(2))) < (6, 0):
        raise ImportError(
            'The CoppeliaSim Python API requires cbor2 >= 6.0.0 '
            f'(found cbor2 {version}).\n'
            'Upgrade it with: python3 -m pip install --upgrade "cbor2>=6.0.0"'
        )

    # cbor2 5.x uses tag_hook(decoder, tag) and has no encoders= argument.
    # If the distribution cannot report its version, verify the API instead.
    if match is None:
        import inspect
        try:
            loads_params = inspect.signature(cbor2.loads).parameters
            dumps_params = inspect.signature(cbor2.dumps).parameters
        except (TypeError, ValueError):
            return
        if 'immutable' not in loads_params or 'encoders' not in dumps_params:
            raise ImportError(
                'The CoppeliaSim Python API requires cbor2 >= 6.0.0 '
                f'(found an incompatible cbor2: {version}).\n'
                'Install it with: python3 -m pip install --upgrade "cbor2>=6.0.0"'
            )


if not hasattr(__import__('builtins'), '_GENERATING_ENUMS_PY'):
    _check_python_version()
    _check_cbor2_version()

from .propertygroup import PropertyGroup
from .object import Object
from .objectarray import ObjectArray
from .color import Color
from .matrix import Matrix, Vector
from .quaternion import Quaternion
from .pose import Pose
from .const import *
if not hasattr(__import__('builtins'), '_GENERATING_ENUMS_PY'):
    from .enums import *

from . import const as sim

app = Object(sim.handle_app)
scene = Object(sim.handle_scene)
self = Object(sim.handle_self)

del sim

# ---------------------------------------------------------------------------
# Lua-module import hook
#
# In an embedded Python script CoppeliaSim's Lua modules are fetched through
# the RPC object: rapi.module('simVision').  After `import sim` this hook makes
# a plain `import simVision` work as well, for Lua modules that do not exist as
# Python files:
#
#     import sim
#     import simVision                 # equivalent to rapi.module('simVision')
#     from simVision import show
#
# Python identifiers cannot contain a dash, so a literal match is tried first
# and then `_` is used as a stand-in for `-`:
#
#     import simIK_2                   # imports the Lua module 'simIK-2'
#
# The finder is appended to sys.meta_path, so real Python modules always win:
# it is only consulted for modules that no other finder could resolve.  It is
# active only once an RPC object is known (`sim._setRapi(...)`, or a global
# `rapi`, as set by the embedded launcher); otherwise imports fail normally.
# ---------------------------------------------------------------------------
import sys as _sys
import types as _types
from importlib import abc as _importlib_abc
from importlib import util as _importlib_util

_rapi = None


def _setRapi(rapi):
    """Internal: set the RPC object used by the Lua-module import hook."""
    global _rapi
    _rapi = rapi


def _getRapi():
    rapi = _rapi
    if rapi is None:
        main = _sys.modules.get('__main__')
        rapi = getattr(main, 'rapi', None) if main is not None else None
    return rapi


class _LuaModuleLoader(_importlib_abc.Loader):
    """Loader that exposes a Lua module (an RPC ModuleProxy) as a Python module."""

    def __init__(self, proxy):
        self._proxy = proxy

    def create_module(self, spec):
        proxy = self._proxy
        module = _types.ModuleType(spec.name)

        def __getattr__(name, _proxy=proxy):
            if name.startswith('__') and name.endswith('__'):
                raise AttributeError(name)
            return getattr(_proxy, name)

        def __dir__():
            return dir(proxy)

        module.__getattr__ = __getattr__
        module.__dir__ = __dir__
        return module

    def exec_module(self, module):
        pass


class _LuaModuleFinder(_importlib_abc.MetaPathFinder):
    """Resolves missing top-level modules through rapi.module(<name>)."""

    def find_spec(self, fullname, path=None, target=None):
        if '.' in fullname:
            return None  # Lua modules are flat, not packages
        rapi = _getRapi()
        if rapi is None:
            return None

        # A literal match wins; otherwise `_` stands for `-` (Python
        # identifiers cannot contain a dash): `import simIK_2` -> 'simIK-2'.
        lua_names = [fullname]
        alt = fullname.replace('_', '-')
        if alt != fullname:
            lua_names.append(alt)

        for lua_name in lua_names:
            try:
                # Only claim modules that really exist on the Lua side: querying
                # __moduleMember loads/validates the module there (and raises for
                # unknown names), so `import doesNotExist` still fails normally.
                rapi.call(None, '__moduleMember', lua_name, [])
                proxy = rapi.module(lua_name)
            except Exception:
                continue
            return _importlib_util.spec_from_loader(
                fullname, _LuaModuleLoader(proxy))
        return None


if not any(isinstance(finder, _LuaModuleFinder) for finder in _sys.meta_path):
    _sys.meta_path.append(_LuaModuleFinder())

# ---------------------------------------------------------------------------
# Lazy Lua classes (same lazy exposure as lua/sim-2.lua)
#
# Lua's sim-2 module resolves sim.Path, sim.MoveToPose, sim.MoveToConfig, ...
# on first access.  In Python those are Lua classes living in the Lua state, so
# they are fetched through the RPC object on first access and cached on this
# module:
#
#     import sim
#     mo = sim.MoveToPose{...}          # Lua class -> LuaObjectProxy
#     path = sim.Path{...}
# ---------------------------------------------------------------------------
_LAZY_LUA_CLASSES = {
    'Motion': 'simMotion.Motion',
    'MoveToConfig': 'simMotion.MoveToConfig',
    'MoveToPose': 'simMotion.MoveToPose',
    'RuckigPosition': 'simMotion.RuckigPosition',
    'RuckigVelocity': 'simMotion.RuckigVelocity',
    'TimeOptimalTrajectory': 'simMotion.TimeOptimalTrajectory',
}


def __getattr__(name):
    if name == 'Path':
        rapi = _getRapi()
        if rapi is None:
            raise AttributeError(
                "'Path' requires an RPC connection (e.g. an embedded script)")
        # The Lua 'sim.Path' module returns the class itself (not a module
        # table), so invoke the module table: __moduleCall on the module name.
        proxy = rapi.module('sim.Path')

        def Path(*args):
            return proxy._invoke((), args)

        value = Path
    else:
        spec = _LAZY_LUA_CLASSES.get(name)
        if spec is None:
            raise AttributeError(f"module 'sim' has no attribute {name!r}")
        rapi = _getRapi()
        if rapi is None:
            raise AttributeError(
                f"{name!r} requires an RPC connection (e.g. an embedded script)")
        module_name, _, class_name = spec.rpartition('.')
        value = getattr(rapi.module(module_name), class_name)

    # Cache on the module, like Lua's sim-2 does (rawset(sim, k, class)).
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(_LAZY_LUA_CLASSES) | {'Path'})
