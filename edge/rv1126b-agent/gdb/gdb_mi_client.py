from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GdbMiResponse:
    command: str
    token: int
    lines: list[str]
    result_class: str | None

    @property
    def ok(self) -> bool:
        return self.result_class in {"done", "running", "connected"}

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


class GdbMiClient:
    """Manage arm-none-eabi-gdb --interpreter=mi2 with tokenized commands."""

    def __init__(self, gdb_path: str = "arm-none-eabi-gdb") -> None:
        self.gdb_path = gdb_path
        self.proc: asyncio.subprocess.Process | None = None
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._reader_task: asyncio.Task[None] | None = None
        self._token = 0
        self.history: list[str] = []

    async def start(self, elf_path: str) -> None:
        if self.proc and self.proc.returncode is None:
            return
        elf = Path(elf_path)
        self.proc = await asyncio.create_subprocess_exec(
            self.gdb_path,
            "--interpreter=mi2",
            "--quiet",
            str(elf),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        self._reader_task = asyncio.create_task(self._read_stdout())
        await asyncio.sleep(0.1)
        await self.command("-gdb-set mi-async on", timeout=5, allow_error=True)
        await self.command("-gdb-set target-async on", timeout=5, allow_error=True)

    async def _read_stdout(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        while True:
            raw = await self.proc.stdout.readline()
            if not raw:
                break
            line = raw.decode(errors="replace").rstrip()
            if line == "(gdb)":
                continue
            self.history.append(line)
            await self._queue.put(line)

    async def command(self, cmd: str, timeout: float = 10, allow_error: bool = False) -> GdbMiResponse:
        if not self.proc or self.proc.returncode is not None:
            raise RuntimeError("GDB is not running")
        assert self.proc.stdin is not None
        self._token += 1
        token = self._token
        self.proc.stdin.write(f"{token}{cmd}\n".encode())
        await self.proc.stdin.drain()

        lines: list[str] = []
        deadline = time.monotonic() + timeout
        result_class: str | None = None
        while time.monotonic() < deadline:
            try:
                line = await asyncio.wait_for(self._queue.get(), timeout=max(0.1, deadline - time.monotonic()))
            except asyncio.TimeoutError as exc:
                raise TimeoutError(f"timeout waiting for {cmd}; got {lines}") from exc
            lines.append(line)
            match = re.match(rf"^{token}\^([a-zA-Z-]+)", line)
            if match:
                result_class = match.group(1)
                if result_class == "error" and not allow_error:
                    raise RuntimeError(f"{cmd} failed: {line}")
                return GdbMiResponse(cmd, token, lines, result_class)
        raise TimeoutError(f"timeout waiting for {cmd}; got {lines}")

    async def command_until_result_or_stop(
        self, cmd: str, timeout: float = 15, allow_error: bool = False
    ) -> GdbMiResponse:
        if not self.proc or self.proc.returncode is not None:
            raise RuntimeError("GDB is not running")
        assert self.proc.stdin is not None
        self._token += 1
        token = self._token
        self.proc.stdin.write(f"{token}{cmd}\n".encode())
        await self.proc.stdin.drain()

        lines: list[str] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = await asyncio.wait_for(self._queue.get(), timeout=max(0.1, deadline - time.monotonic()))
            except asyncio.TimeoutError as exc:
                raise TimeoutError(f"timeout waiting for {cmd}; got {lines}") from exc
            lines.append(line)
            if line.startswith("*stopped"):
                return GdbMiResponse(cmd, token, lines, "done")
            match = re.match(rf"^{token}\^([a-zA-Z-]+)", line)
            if match:
                result_class = match.group(1)
                if result_class == "error" and not allow_error:
                    raise RuntimeError(f"{cmd} failed: {line}")
                return GdbMiResponse(cmd, token, lines, result_class)
        raise TimeoutError(f"timeout waiting for {cmd}; got {lines}")

    async def wait_stopped(self, timeout: float = 15, previous: list[str] | None = None) -> GdbMiResponse:
        lines = list(previous or [])
        if any(line.startswith("*stopped") for line in lines):
            return GdbMiResponse("wait_stopped", self._token, lines, "done")

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = await asyncio.wait_for(self._queue.get(), timeout=max(0.1, deadline - time.monotonic()))
            except asyncio.TimeoutError as exc:
                raise TimeoutError(f"timeout waiting for stop; got {lines}") from exc
            lines.append(line)
            if line.startswith("*stopped"):
                return GdbMiResponse("wait_stopped", self._token, lines, "done")
        raise TimeoutError(f"timeout waiting for stop; got {lines}")

    async def close(self) -> None:
        if self.proc and self.proc.returncode is None:
            try:
                await self.command("-gdb-exit", timeout=5, allow_error=True)
            except Exception:
                self.proc.terminate()
                try:
                    await asyncio.wait_for(self.proc.wait(), timeout=3)
                except asyncio.TimeoutError:
                    self.proc.kill()
                    await self.proc.wait()
        if self._reader_task:
            await asyncio.gather(self._reader_task, return_exceptions=True)


