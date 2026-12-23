"""Deterministic stand-in for the py-genlayer runtime.

The real GenVM, its web access and its LLM are only reachable on a running
network. This module installs a fake `genlayer` package into `sys.modules`
so `contracts/license_gate.py` imports unchanged and the state machine, the
custom-consensus validator and the error classification can be tested with a
scripted judge and a scripted web.

It is a test harness, not an emulator: it models exactly the surface the
contract touches — storage containers, decorators, `gl.message`,
`gl.nondet.web.get`, `gl.nondet.exec_prompt`, `gl.vm.run_nondet_unsafe`,
`gl.vm.Return`, `gl.vm.UserError`.
"""

from __future__ import annotations

import sys
import types

__all__ = [
    "install",
    "RUNTIME",
    "set_sender",
    "UserError",
    "Return",
    "ConsensusFailure",
]


class UserError(Exception):
    """Stands in for gl.vm.UserError; carries `.message` like the real one."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = str(message)


class Return:
    """Stands in for gl.vm.Return: a successful leader result."""

    def __init__(self, calldata: str):
        self.calldata = calldata


class ConsensusFailure(Exception):
    """Raised when validators do not agree with the leader."""


class _Message:
    def __init__(self):
        self.sender_address = "0x0000000000000000000000000000000000000001"


class _Page:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self.body = body


class _Web:
    def __init__(self, runtime: "Runtime"):
        self._runtime = runtime

    def get(self, url: str) -> _Page:
        page = self._runtime.pages.get(url)
        if page is None:
            return _Page(404, b"")
        return _Page(page[0], page[1])


class Runtime:
    """Shared, reset-per-test state for the fake network and the fake judge."""

    def __init__(self):
        self.message = _Message()
        self.web = _Web(self)
        self.reset()

    def reset(self) -> None:
        self.pages: dict[str, tuple[int, bytes]] = {}
        self.judges: list = []
        self.prompts: list[str] = []
        self.nondet_calls = 0

    # --- test-facing controls -------------------------------------------
    def serve(self, url: str, text: str, status: int = 200) -> None:
        body = text.encode("utf-8") if isinstance(text, str) else text
        self.pages[url] = (status, body)

    def judge(self, *responses) -> None:
        """Queue judge responses. Each assess() consumes one per
        (leader, validator) run that reaches the judge."""
        self.judges.extend(responses)

    # --- runtime surface -------------------------------------------------
    def exec_prompt(self, prompt: str, response_format: str | None = None):
        self.prompts.append(prompt)
        if not self.judges:
            raise UserError("[LLM_ERROR] scripted judge queue is empty")
        out = self.judges.pop(0)
        if isinstance(out, Exception):
            raise out
        return out

    def run_nondet_unsafe(self, leader_fn, validator_fn) -> str:
        self.nondet_calls += 1
        try:
            leader_result = Return(leader_fn())
        except Exception as exc:  # noqa: BLE001 - mirrors an errored leader
            leader_result = exc
        try:
            agreed = bool(validator_fn(leader_result))
        except Exception:  # noqa: BLE001 - a validator that blows up disagrees
            agreed = False
        if not agreed:
            raise ConsensusFailure("validators did not agree with the leader")
        if isinstance(leader_result, Exception):
            raise leader_result
        return leader_result.calldata


RUNTIME = Runtime()


def set_sender(address: str) -> None:
    RUNTIME.message.sender_address = address


# --------------------------------------------------------------------------
# genlayer package surface
# --------------------------------------------------------------------------

class Contract:
    """Storage is declared with class annotations; materialise them on
    instantiation exactly as the GenVM does for `TreeMap` / `DynArray` / `u256`."""

    def __new__(cls, *args, **kwargs):
        inst = object.__new__(cls)
        for name, annotation in getattr(cls, "__annotations__", {}).items():
            origin = getattr(annotation, "__origin__", annotation)
            if origin is dict:
                setattr(inst, name, {})
            elif origin is list:
                setattr(inst, name, [])
            else:
                setattr(inst, name, 0)
        return inst


def _write(fn):
    return fn


def _view(fn):
    return fn


def install():
    """Install the fake `genlayer` module (idempotent)."""
    existing = sys.modules.get("genlayer")
    if existing is not None and getattr(existing, "__licensegate_stub__", False):
        return existing

    vm = types.ModuleType("genlayer.vm")
    vm.UserError = UserError
    vm.Return = Return
    vm.run_nondet_unsafe = RUNTIME.run_nondet_unsafe

    nondet = types.ModuleType("genlayer.nondet")
    nondet.web = RUNTIME.web
    nondet.exec_prompt = RUNTIME.exec_prompt

    public = types.ModuleType("genlayer.public")
    public.write = _write
    public.view = _view

    gl = types.ModuleType("genlayer.gl")
    gl.vm = vm
    gl.nondet = nondet
    gl.public = public
    gl.message = RUNTIME.message
    gl.Contract = Contract

    package = types.ModuleType("genlayer")
    package.__licensegate_stub__ = True
    package.__all__ = ["gl", "TreeMap", "DynArray", "u256"]
    package.gl = gl
    package.TreeMap = dict
    package.DynArray = list
    package.u256 = int
    package.vm = vm
    package.nondet = nondet
    package.public = public

    sys.modules["genlayer"] = package
    sys.modules["genlayer.gl"] = gl
    sys.modules["genlayer.vm"] = vm
    sys.modules["genlayer.nondet"] = nondet
    sys.modules["genlayer.public"] = public
    return package
