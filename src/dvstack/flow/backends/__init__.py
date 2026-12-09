from .. import FlowError
from .base import Backend
from .vcs import VcsBackend
from .verilator import VerilatorBackend

BACKENDS: dict[str, type[Backend]] = {VerilatorBackend.name: VerilatorBackend,
                                     VcsBackend.name: VcsBackend}


def get_backend(sim: str, toolchain: dict) -> Backend:
    cls = BACKENDS.get(sim)
    if cls is None:
        raise FlowError(f"unknown simulator {sim!r}; supported: {sorted(BACKENDS)}")
    return cls(toolchain)
