from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class JLinkStatus:
    running: bool
    connected: bool
    target_voltage: str | None
    lines: list[str]


class JLinkServer:
    def __init__(self, executable: str = "JLinkGDBServer", workdir: Path | None = None) -> None:
        self.executable = executable
        self.workdir = workdir
        self.proc: asyncio.subprocess.Process | None = None
        self.lines: list[str] = []
        self._reader_task: asyncio.Task[None] | None = None

    async def start(
        self,
        device: str = "STM32F103C8",
        iface: str = "SWD",
        speed: int = 4000,
        port: int = 2331,
        timeout: float = 10,
    ) -> JLinkStatus:
        if self.proc and self.proc.returncode is None:
            return self.status()

        args = [
            self.executable,
            "-device",
            device,
            "-if",
            iface,
            "-speed",
            str(speed),
            "-port",
            str(port),
            "-singlerun",
            "-nogui",
        ]
        self.proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(self.workdir) if self.workdir else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        self._reader_task = asyncio.create_task(self._read_stdout())

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.status()
            if any("Waiting for GDB connection" in line or "Listening on TCP/IP port" in line for line in self.lines):
                return status
            if self.proc.returncode is not None:
                return status
            await asyncio.sleep(0.1)
        return self.status()

    async def _read_stdout(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        while True:
            raw = await self.proc.stdout.readline()
            if not raw:
                break
            self.lines.append(raw.decode(errors="replace").rstrip())

    def status(self) -> JLinkStatus:
        text = "\n".join(self.lines)
        voltage = None
        marker = "Target voltage:"
        if marker in text:
            tail = text.split(marker, 1)[1].splitlines()[0].strip()
            voltage = tail
        return JLinkStatus(
            running=self.proc is not None and self.proc.returncode is None,
            connected="Connected to target" in text,
            target_voltage=voltage,
            lines=list(self.lines),
        )

    async def stop(self) -> None:
        if self.proc and self.proc.returncode is None:
            self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                self.proc.kill()
                await self.proc.wait()
        if self._reader_task:
            await asyncio.gather(self._reader_task, return_exceptions=True)


