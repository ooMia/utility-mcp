"""Opt-in pytest plugin. Emit only on the controller for external timing."""

import json

import pytest

_worker = False


def pytest_configure(config):
    global _worker
    _worker = hasattr(config, "workerinput")


def failure_cause(exc):
    """Extract an observed response without storing argument or result payloads."""
    if isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
        return failure_cause(exc.exceptions[0])
    if isinstance(exc, AssertionError):
        tb = exc.__traceback__
        while tb and tb.tb_next:
            tb = tb.tb_next
        if tb and tb.tb_frame.f_code.co_filename.endswith(
            "/tests/integration/client_helpers.py"
        ):
            values = tb.tb_frame.f_locals
            if (
                values.get("error") is True
                and getattr(values.get("response"), "is_error", None) is False
            ):
                return (
                    f"unexpected success: {values['name']} {values['args'].get('tid')}"
                )
    return type(exc).__name__


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.failed and call.excinfo is not None:
        report.user_properties.append(("p5_cause", failure_cause(call.excinfo.value)))
    if report.when == "setup":
        report.user_properties.append(("p5_fixtures", sorted(item.fixturenames)))


def pytest_runtest_logreport(report):
    if _worker:
        return
    message = ""
    if report.failed:
        message = dict(report.user_properties).get("p5_cause", "")
    elif report.skipped:
        message = (
            str(report.longrepr[-1])
            if isinstance(report.longrepr, tuple)
            else "skipped"
        )
    payload = [
        report.nodeid,
        report.when,
        report.outcome,
        report.duration * 1000,
        message,
        dict(report.user_properties).get("p5_fixtures", []),
    ]
    print("\nP5-REPORT " + json.dumps(payload), flush=True)
