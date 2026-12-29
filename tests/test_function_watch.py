import asyncio
import inspect
import sys
import threading
import types

import pytest
from conftest import FakeTransport

from deployangel import function_watch
from deployangel.core import work
from deployangel.agent import Agent
from deployangel.config import Configuration
from deployangel.core.transport import Result
from deployangel.function_watch import FunctionWatch, parse_version, satisfies

MODES = [pytest.param(True, id="sys.monitoring"), pytest.param(False, id="wrapping")]
needs_monitoring = sys.version_info < (3, 12)


@pytest.fixture
def module():
    """A module the app has imported, defined fresh for each test."""
    source = '''
import functools

def escape(value, quote=True, *, strict=False):
    return f"escaped {value} {quote} {strict}"

def explode():
    raise ValueError("bad input")

async def fetch(value):
    return f"fetched {value}"

class Parser:
    def parse(self, text):
        return f"parsed {text}"

    @classmethod
    def build(cls, value):
        return f"built {value} by {cls.__name__}"

    @staticmethod
    def clean(value):
        return f"clean {value}"

    class Inner:
        def run(self):
            return "ran"

def deco(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        return fn(*args, **kwargs)
    return wrapper

@deco
def tagged(value):
    return f"tagged {value}"

@deco
def untagged(value):
    return value
'''
    mod = types.ModuleType("watchfixture")
    mod.__file__ = "watchfixture.py"
    exec(compile(source, "watchfixture.py", "exec"), mod.__dict__)
    sys.modules["watchfixture"] = mod
    yield mod
    sys.modules.pop("watchfixture", None)


def make_watch(monitoring, version="1.2.3"):
    if monitoring and needs_monitoring:
        pytest.skip("sys.monitoring needs Python 3.12")
    watch = FunctionWatch(packages=lambda: {"fakepkg": version}, monitoring=monitoring)
    return watch


def listing(*keys, version="v1", affected=("<2",)):
    return {"version": version, "functions": [{"key": key, "package": "FakePkg", "affected": list(affected)} for key in keys]}


def counts(watch):
    return {entry["key"]: (entry["count"], entry["http"], entry["job"]) for entry in watch.drain()}


@pytest.fixture(autouse=True)
def release_monitoring():
    yield
    if sys.version_info >= (3, 12):
        for tool in function_watch.TOOL_IDS:
            if sys.monitoring.get_tool(tool) == function_watch.TOOL_NAME:
                sys.monitoring.set_events(tool, 0)
                sys.monitoring.register_callback(tool, sys.monitoring.events.PY_START, None)
                sys.monitoring.free_tool_id(tool)


@pytest.mark.parametrize("monitoring", MODES)
def test_counts_calls_and_passes_everything_through(module, monitoring):
    watch = make_watch(monitoring)
    watch.update(listing("watchfixture:escape"))
    watch.install_pending()

    assert module.escape("x", False, strict=True) == "escaped x False True"
    assert counts(watch) == {"watchfixture:escape": (1, 0, 0)}


@pytest.mark.parametrize("monitoring", MODES)
def test_says_whether_each_call_was_in_a_request_or_a_job(module, monitoring):
    watch = make_watch(monitoring)
    watch.update(listing("watchfixture:escape"))
    watch.install_pending()

    token = work.begin(work.HTTP)
    module.escape("a")
    module.escape("b")
    work.end(token)
    token = work.begin(work.JOB)
    module.escape("c")
    work.end(token)
    module.escape("d")

    assert counts(watch) == {"watchfixture:escape": (4, 2, 1)}


@pytest.mark.parametrize("monitoring", MODES)
def test_lets_exceptions_through(module, monitoring):
    watch = make_watch(monitoring)
    watch.update(listing("watchfixture:explode"))
    watch.install_pending()

    with pytest.raises(ValueError, match="bad input"):
        module.explode()
    assert counts(watch) == {"watchfixture:explode": (1, 0, 0)}


@pytest.mark.parametrize("monitoring", MODES)
def test_watches_methods_classmethods_staticmethods_and_nested_classes(module, monitoring):
    watch = make_watch(monitoring)
    watch.update(listing("watchfixture:Parser.parse", "watchfixture:Parser.build", "watchfixture:Parser.clean",
                         "watchfixture:Parser.Inner.run"))
    watch.install_pending()

    assert module.Parser().parse("t") == "parsed t"
    assert module.Parser.build("v") == "built v by Parser"
    assert module.Parser().clean("c") == "clean c"
    assert module.Parser.Inner().run() == "ran"
    assert counts(watch) == {"watchfixture:Parser.parse": (1, 0, 0), "watchfixture:Parser.build": (1, 0, 0),
                             "watchfixture:Parser.clean": (1, 0, 0), "watchfixture:Parser.Inner.run": (1, 0, 0)}


@pytest.mark.parametrize("monitoring", MODES)
def test_keeps_a_coroutine_function_a_coroutine_function(module, monitoring):
    watch = make_watch(monitoring)
    watch.update(listing("watchfixture:fetch"))
    watch.install_pending()

    assert inspect.iscoroutinefunction(module.fetch)
    assert asyncio.run(module.fetch("x")) == "fetched x"
    assert counts(watch) == {"watchfixture:fetch": (1, 0, 0)}


@pytest.mark.skipif(needs_monitoring, reason="sys.monitoring needs Python 3.12")
def test_counts_calls_through_references_taken_before_watching(module):
    watch = make_watch(True)
    escape = module.escape  # as `from watchfixture import escape` would
    watch.update(listing("watchfixture:escape"))
    watch.install_pending()

    escape("x")
    assert module.escape is escape  # the function itself is left alone
    assert counts(watch) == {"watchfixture:escape": (1, 0, 0)}


@pytest.mark.skipif(needs_monitoring, reason="sys.monitoring needs Python 3.12")
def test_watches_the_inner_function_of_a_decorated_one_not_the_shared_wrapper(module):
    watch = make_watch(True)
    watch.update(listing("watchfixture:tagged"))
    watch.install_pending()

    assert module.tagged("x") == "tagged x"
    module.untagged("y")  # runs the same wrapper code object
    assert counts(watch) == {"watchfixture:tagged": (1, 0, 0)}


@pytest.mark.parametrize("monitoring", MODES)
def test_watches_nothing_when_the_package_isnt_installed_at_an_affected_version(module, monitoring):
    watch = make_watch(monitoring, version="2.1")
    watch.update({"version": "v1", "functions": [
        {"key": "watchfixture:escape", "package": "fakepkg", "affected": [">=1.0, <2.0", ">=3"]},
        {"key": "watchfixture:explode", "package": "otherpkg", "affected": []}]})
    watch.install_pending()
    module.escape("x")

    assert watch.drain() == []


@pytest.mark.parametrize("monitoring", MODES)
def test_waits_for_a_module_that_isnt_imported_yet_without_importing_it(module, monitoring):
    watch = make_watch(monitoring)
    watch.update(listing("watchfixture_later:run", "watchfixture:Missing.run"))
    watch.install_pending()

    assert "watchfixture_later" not in sys.modules
    assert watch.drain() == []

    later = types.ModuleType("watchfixture_later")
    exec("def run():\n    return 'ran'\n", later.__dict__)
    later.run.__module__ = "watchfixture_later"
    sys.modules["watchfixture_later"] = later
    try:
        watch.install_pending()
        later.run()
        assert counts(watch) == {"watchfixture_later:run": (1, 0, 0)}
    finally:
        sys.modules.pop("watchfixture_later", None)


def test_skips_keys_it_cant_watch(module):
    watch = make_watch(False)
    watch.update(listing("watchfixture:nope", "watchfixture", "watchfixture:<locals>.x", "os.system; exit:x",
                         "watchfixture:Parser.missing", "watchfixture:escape.__call__"))
    watch.install_pending()

    assert watch.drain() == []


@pytest.mark.parametrize("monitoring", MODES)
def test_stops_watching_a_function_the_new_list_drops(module, monitoring):
    watch = make_watch(monitoring)
    original = module.escape
    watch.update(listing("watchfixture:escape"))
    watch.install_pending()
    watch.update(listing(version="v2"))
    module.escape("x")

    assert watch.drain() == []
    assert module.escape is original

    watch.update(listing("watchfixture:escape", version="v3"))
    watch.install_pending()
    module.escape("x")
    assert counts(watch) == {"watchfixture:escape": (1, 0, 0)}


def test_ignores_a_list_it_already_has_and_a_malformed_one(module):
    watch = make_watch(False)
    assert watch.update(listing("watchfixture:escape")) is True
    assert watch.update(listing("watchfixture:escape")) is False
    assert watch.update({"functions": []}) is False
    assert watch.update("nope") is False
    assert watch.version == "v1"


@pytest.mark.parametrize("monitoring", MODES)
def test_doesnt_count_calls_deployangels_own_threads_make(module, monitoring):
    watch = make_watch(monitoring)
    watch.update(listing("watchfixture:escape"))
    watch.install_pending()

    def reporter():
        watch.skip_current_thread()
        module.escape("x")
    thread = threading.Thread(target=reporter)
    thread.start()
    thread.join()

    assert counts(watch) == {"watchfixture:escape": (0, 0, 0)}


def test_starts_the_counts_over_in_a_forked_child(module):
    watch = make_watch(False)
    watch.update(listing("watchfixture:escape"))
    watch.install_pending()
    module.escape("x")
    watch.after_fork()

    assert counts(watch) == {"watchfixture:escape": (0, 0, 0)}


def test_never_raises_into_the_app_if_counting_fails(module, monkeypatch):
    watch = make_watch(False)
    watch.update(listing("watchfixture:escape"))
    watch.install_pending()
    monkeypatch.setattr(function_watch.work, "current", lambda: 1 / 0)

    assert module.escape("x").startswith("escaped x")


@pytest.mark.parametrize("version, specifiers, expected", [
    ("4.2.16", ">=4.2, <4.2.17", True),
    ("4.2.17", ">=4.2, <4.2.17", False),
    ("5.1", ">=5.1, <5.1.4", True),
    ("5.1.0", "<5.1", False),
    ("2.0.0rc1", "<2.0.0", True),
    ("2.0.0.dev1", "<2.0.0a1", True),
    ("2.0.0.post1", ">2.0.0", True),
    ("1.26.18", "<1.26.19", True),
    ("1.2.5", "==1.2.*", True),
    ("1.3", "==1.2.*", False),
    ("1.3", "!=1.2.*", True),
    ("2.2.4", "~=2.2", True),
    ("3.0", "~=2.2", False),
    ("1!1.0", ">=2.0", True),
    ("not-a-version", "<2", False),
    ("1.0", "<<2", False),
])
def test_matches_pep_440_versions(version, specifiers, expected):
    assert satisfies(version, specifiers) is expected


def test_orders_pre_dev_and_post_releases():
    assert parse_version("1.0.dev0") < parse_version("1.0a1") < parse_version("1.0b2") < parse_version("1.0rc1")
    assert parse_version("1.0rc1") < parse_version("1.0") == parse_version("1.0.0") < parse_version("1.0.post1")
    assert parse_version("1.0a1.dev1") < parse_version("1.0a1")


def make_agent(fake_clock, transport=None, **options):
    config = Configuration(env={})
    config.update(token="da_test", revision="abc1234", file_digests=False, **options)
    return Agent(config=config, environment="production", root="/app", framework="django", framework_version="5.2",
                 env={"DYNO": "web.1"}, transport=transport or FakeTransport(), clock=fake_clock)


@pytest.fixture
def shared_watch(monkeypatch):
    watch = FunctionWatch(packages=lambda: {"fakepkg": "1.0"}, monitoring=False)
    monkeypatch.setattr(function_watch, "_instance", watch)
    return watch


def test_agent_tells_the_cloud_it_watches_functions_before_it_has_a_list(fake_clock, shared_watch):
    agent = make_agent(fake_clock)
    fake_clock.advance(60)
    agent.flush()

    assert agent._transport.telemetry()[0]["function_watch"] == {"version": None, "functions": []}


def test_agent_takes_the_list_from_the_reply_and_reports_calls(fake_clock, shared_watch, module):
    reply = {"accepted": True, "function_watch": listing("watchfixture:escape", affected=["<2"])}
    agent = make_agent(fake_clock, FakeTransport(Result("ok", 202, None, reply)))
    fake_clock.advance(60)
    agent.flush()
    agent._install_watched_functions()
    module.escape("x")
    fake_clock.advance(60)
    agent.flush()

    assert agent._transport.telemetry()[-1]["function_watch"] == {
        "version": "v1", "functions": [{"key": "watchfixture:escape", "count": 1, "http": 0, "job": 0}]}


def test_agent_sends_nothing_about_functions_when_advisories_are_off(fake_clock, shared_watch):
    agent = make_agent(fake_clock, advisories=False)
    fake_clock.advance(60)
    agent.flush()

    assert "function_watch" not in agent._transport.telemetry()[0]


def test_metadata_lists_installed_packages_unless_advisories_are_off(tmp_path):
    from deployangel.metadata import Metadata

    config = Configuration(env={})
    config.update(file_digests=False)
    packages = Metadata(config, str(tmp_path), "production").to_protocol()["packages"]
    assert {"ecosystem": "PyPI", "name": "pytest", "version": pytest.__version__} in packages
    assert [p["name"] for p in packages] == sorted(p["name"] for p in packages)

    config.update(advisories=False)
    assert "packages" not in Metadata(config, str(tmp_path), "production").to_protocol()
