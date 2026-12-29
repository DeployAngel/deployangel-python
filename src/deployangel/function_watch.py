"""Counts calls to the functions security advisories name, so DeployAngel can
say whether a vulnerable code path actually runs in production.

The cloud sends the list (a function, its package, and the package's
affected versions) in reply to telemetry. A function is watched only when its
package is installed at an affected version and its module is already
imported: the agent never imports a module itself, and tries again each
minute for one imported later.

A function is named "module:qualname" (django.utils.html:urlize,
django.http.request:HttpRequest.get_host), the module being where it's
defined. On Python 3.12 and later, watching uses sys.monitoring: a PY_START
event on the function's own code object, which counts every call, however
the caller got hold of the function, and leaves the function itself alone.
Before 3.12, or when every free monitoring tool id is taken, the function is
replaced on its module or class by a wrapper that counts and calls it. Code
that imported the function by name before then (from x import f) keeps the
original, so some calls may go uncounted. Arguments, return values, and
exceptions pass through untouched either way, and a function the list drops
is unwatched.

One per process, shared by every agent the process starts. A forked child
keeps the parent's watching but not its counts."""

from __future__ import annotations

import functools
import inspect
import re
import sys
import threading
import types
from typing import Callable, Optional

from deployangel.core import work

MAX_FUNCTIONS = 200
KEY = re.compile(r"^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*):([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)$")
TOOL_NAME = "deployangel"
# sys.monitoring tool ids left free by convention: 0 is debuggers, 1
# coverage, 2 profilers, 5 optimizers.
TOOL_IDS = (4, 3)


def normalize(name: str) -> str:
    """A package name as PyPI compares names (PEP 503)."""
    return re.sub(r"[-_.]+", "-", str(name)).lower()


def installed_packages() -> dict:
    """{normalized name: version} for every installed distribution."""
    from importlib import metadata

    packages = {}
    for dist in metadata.distributions():
        try:
            name = dist.metadata["Name"]
            if name and dist.version:
                packages.setdefault(normalize(name), dist.version)
        except Exception:
            continue
    return packages


class Function:
    __slots__ = ("key", "package", "affected", "module", "qualname")

    def __init__(self, key: str, package: str, affected: list):
        self.key = key
        self.package = normalize(package)
        self.affected = affected
        self.module, self.qualname = key.split(":", 1)


class FunctionWatch:
    def __init__(self, packages: Callable[[], dict] = installed_packages, monitoring: Optional[bool] = None):
        self._packages_source = packages
        self._packages: Optional[dict] = None
        self._lock = threading.Lock()
        self.version: Optional[str] = None
        self._pending: dict = {}  # key -> Function not watched yet
        self._active: dict = {}  # index -> key, watched and on the current list
        self._watched: dict = {}  # key -> (index, undo), everything ever watched and not undone
        self._counts: dict = {}
        self._next_index = 0
        self._skip_threads: set = set()
        self._monitoring = (sys.version_info >= (3, 12)) if monitoring is None else monitoring
        self._tool: Optional[int] = None
        self._codes: dict = {}  # code object -> index, for sys.monitoring

    def update(self, data) -> bool:
        """Replaces the list from the cloud's reply. Returns whether it changed."""
        try:
            if not isinstance(data, dict) or not isinstance(data.get("version"), str) or data["version"] == self.version:
                return False
            functions = [f for f in (self._parse(entry) for entry in list(data.get("functions") or [])[:MAX_FUNCTIONS]) if f]
            wanted = {f.key: f for f in functions if self._affected(f)}
            with self._lock:
                self.version = data["version"]
                for key in [key for key in self._watched if key not in wanted]:
                    self._unwatch(key)
                self._active = {index: key for key, (index, _) in self._watched.items()}
                self._pending = {key: f for key, f in wanted.items() if key not in self._watched}
                self._counts = {index: counts for index, counts in self._counts.items() if index in self._active}
            return True
        except Exception:
            return False

    def install_pending(self) -> None:
        """Watches each pending function whose module is imported by now.
        Called from the reporter thread each minute, never from a request."""
        for function in list(self._pending.values()):
            try:
                self._install(function)
            except Exception:
                # Left pending: a module that's half imported may be ready
                # next time.
                pass

    def hit(self, index: int) -> None:
        try:
            if threading.get_ident() in self._skip_threads:
                return
            unit = work.current()
            with self._lock:
                if index not in self._active:
                    return
                counts = self._counts.get(index)
                if counts is None:
                    counts = self._counts[index] = [0, 0, 0]
                counts[0] += 1
                if unit == work.HTTP:
                    counts[1] += 1
                elif unit == work.JOB:
                    counts[2] += 1
        except Exception:
            pass

    def drain(self) -> list:
        """The counts since the last drain, for every watched function, those
        called zero times included: an entry tells the cloud the function was
        watched, so no calls means "not called", not "not watched"."""
        with self._lock:
            drained = []
            for index, key in self._active.items():
                count, http, job = self._counts.get(index, (0, 0, 0))
                drained.append({"key": key, "count": count, "http": http, "job": job})
            self._counts = {}
            return drained

    def to_protocol(self) -> dict:
        return {"version": self.version, "functions": self.drain()}

    def skip_current_thread(self) -> None:
        """DeployAngel's own threads: a call the agent makes itself isn't counted."""
        self._skip_threads.add(threading.get_ident())

    def after_fork(self) -> None:
        self._lock = threading.Lock()
        self._counts = {}
        self._skip_threads = set()

    @staticmethod
    def _parse(entry) -> Optional[Function]:
        if not isinstance(entry, dict):
            return None
        key, package = entry.get("key"), entry.get("package")
        if not isinstance(key, str) or not KEY.match(key) or "<" in key or not isinstance(package, str) or not package:
            return None
        affected = [r for r in (entry.get("affected") or []) if isinstance(r, str)]
        return Function(key, package, affected)

    def _affected(self, function: Function) -> bool:
        """Each range is PEP 440 specifiers joined by commas, all of which
        must hold; any range is enough. No range means every version."""
        if self._packages is None:
            self._packages = self._packages_source()
        version = self._packages.get(function.package)
        if version is None:
            return False
        if not function.affected:
            return True
        return any(satisfies(version, r) for r in function.affected)

    def _install(self, function: Function) -> None:
        module = sys.modules.get(function.module)
        if module is None:
            return
        owner, name, raw = _lookup(module, function.qualname)
        if raw is None:
            return
        fn = raw.__func__ if isinstance(raw, (classmethod, staticmethod)) else raw
        if not isinstance(fn, types.FunctionType):
            return
        with self._lock:
            if function.key in self._watched:
                return
            index = self._next_index = self._next_index + 1
        undo = self._monitor(fn, function.qualname, index) if self._monitoring else None
        if undo is None:
            undo = self._wrap(owner, name, raw, fn, index)
        with self._lock:
            self._watched[function.key] = (index, undo)
            self._active[index] = function.key
            self._pending.pop(function.key, None)

    def _monitor(self, fn, qualname: str, index: int):
        """A PY_START event on the function's own code object. A decorated
        function's wrapper code is often shared by everything the decorator
        wraps, so the innermost function's code is watched, and only if it
        is the function named."""
        monitoring = getattr(sys, "monitoring", None)
        if monitoring is None or not self._ensure_tool(monitoring):
            return None
        code = inspect.unwrap(fn).__code__
        if getattr(code, "co_qualname", qualname) != qualname:
            return None
        self._codes[code] = index
        monitoring.set_local_events(self._tool, code, monitoring.get_local_events(self._tool, code) | monitoring.events.PY_START)

        def undo():
            self._codes.pop(code, None)
            monitoring.set_local_events(self._tool, code, 0)
        return undo

    def _ensure_tool(self, monitoring) -> bool:
        if self._tool is not None:
            return True
        for tool in TOOL_IDS:
            try:
                monitoring.use_tool_id(tool, TOOL_NAME)
            except ValueError:
                continue
            monitoring.register_callback(tool, monitoring.events.PY_START, self._on_start)
            self._tool = tool
            return True
        return False

    def _on_start(self, code, _offset):
        index = self._codes.get(code)
        if index is not None:
            self.hit(index)

    def _wrap(self, owner, name: str, raw, fn, index: int):
        """Replaces the function on its module or class with one that counts
        and calls it. Coroutine functions get a coroutine wrapper, so code
        that checks for one (async views) still finds it."""
        hit = self.hit
        if inspect.iscoroutinefunction(fn):
            async def wrapper(*args, **kwargs):
                hit(index)
                return await fn(*args, **kwargs)
        else:
            def wrapper(*args, **kwargs):
                hit(index)
                return fn(*args, **kwargs)
        wrapper = functools.wraps(fn)(wrapper)
        if isinstance(raw, classmethod):
            replacement = classmethod(wrapper)
        elif isinstance(raw, staticmethod):
            replacement = staticmethod(wrapper)
        else:
            replacement = wrapper
        setattr(owner, name, replacement)

        def undo():
            if vars(owner).get(name) is replacement:
                setattr(owner, name, raw)
        return undo

    def _unwatch(self, key: str) -> None:
        index, undo = self._watched.pop(key)
        self._active.pop(index, None)
        try:
            undo()
        except Exception:
            pass


def _lookup(module, qualname: str):
    """(owner, name, raw attribute) for a qualname, from each owner's own
    namespace: never a module's __getattr__ (which may import), never an
    inherited attribute."""
    parts = qualname.split(".")
    owner = module
    for part in parts[:-1]:
        owner = vars(owner).get(part)
        if not isinstance(owner, type):
            return None, None, None
    try:
        return owner, parts[-1], vars(owner).get(parts[-1])
    except TypeError:
        return None, None, None


# PEP 440 versions and specifiers, enough to tell whether an installed
# version is in an advisory's affected range, with the standard library only
# (the agent has no dependencies).
_VERSION = re.compile(
    r"^\s*v?(?:(\d+)!)?(\d+(?:\.\d+)*)"
    r"(?:[-_.]?(a|b|c|rc|alpha|beta|pre|preview)[-_.]?(\d*))?"
    r"(?:-(\d+)|[-_.]?(?:post|rev|r)[-_.]?(\d*))?"
    r"(?:[-_.]?dev[-_.]?(\d*))?"
    r"(?:\+[a-z0-9]+(?:[-_.][a-z0-9]+)*)?\s*$",
    re.IGNORECASE,
)
_PRE = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "c": 2, "rc": 2, "pre": 2, "preview": 2}
_SPECIFIER = re.compile(r"^\s*(~=|===|==|!=|<=|>=|<|>)\s*(\S+)\s*$")


def parse_version(text: str):
    """A comparable key for a version, or None if it isn't PEP 440."""
    match = _VERSION.match(str(text))
    if not match:
        return None
    # A marker that's absent is None; one without a number ("1.0.post") is "".
    epoch, release, pre, pre_n, post_implicit, post_n, dev = match.groups()
    numbers = [int(n) for n in release.split(".")]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    has_post = post_implicit is not None or post_n is not None
    post = int(post_implicit or post_n or 0) if has_post else -1
    if pre:
        pre_key = (_PRE[pre.lower()], int(pre_n or 0))
    elif dev is not None and not has_post:
        pre_key = (-1, 0)  # 1.0.dev1 sorts before 1.0a1
    else:
        pre_key = (3, 0)
    dev_key = int(dev or 0) if dev is not None else float("inf")
    return (int(epoch or 0), tuple(numbers), pre_key, post, dev_key)


def _release(text: str) -> list:
    match = _VERSION.match(text)
    return [int(n) for n in match.group(2).split(".")] if match else []


def satisfies(version: str, specifiers: str) -> bool:
    """Whether version meets every comma-joined specifier. An unreadable
    version or specifier never matches."""
    key = parse_version(version)
    if key is None:
        return False
    for part in specifiers.split(","):
        if not part.strip():
            continue
        match = _SPECIFIER.match(part)
        if not match:
            return False
        operator, target = match.groups()
        if operator == "===":
            if version.strip() != target:
                return False
            continue
        if target.endswith(".*"):
            if operator not in ("==", "!="):
                return False
            prefix = _release(target[:-2])
            installed = _release(version)
            matches = installed[:len(prefix)] + [0] * max(0, len(prefix) - len(installed)) == prefix
            if matches != (operator == "=="):
                return False
            continue
        bound = parse_version(target)
        if bound is None:
            return False
        if operator == "~=":
            release = _release(target)
            if len(release) < 2 or key < bound:
                return False
            prefix = release[:-1]
            installed = _release(version)
            if installed[:len(prefix)] + [0] * max(0, len(prefix) - len(installed)) != prefix:
                return False
            continue
        if not {"==": key == bound, "!=": key != bound, "<": key < bound, "<=": key <= bound,
                ">": key > bound, ">=": key >= bound}[operator]:
            return False
    return True


_instance: Optional[FunctionWatch] = None
_instance_lock = threading.Lock()


def instance() -> FunctionWatch:
    global _instance
    if _instance is None:
        with _instance_lock:
            if _instance is None:
                _instance = FunctionWatch()
    return _instance
