import os
import shutil
import subprocess
from typing import Any


class LarkCLI:
    def __init__(self, executable: str = "lark-cli") -> None:
        self.executable = self._resolve_executable(executable)

    def _resolve_executable(self, executable: str) -> str:
        env_path = os.getenv("LARK_CLI_PATH")
        if env_path:
            return env_path
        candidates = [executable, f"{executable}.cmd", f"{executable}.CMD", f"{executable}.exe"]
        for candidate in candidates:
            found = shutil.which(candidate)
            if found:
                return found
        return executable

    def available(self) -> bool:
        return shutil.which(self.executable) is not None or os.path.exists(self.executable)

    def run(self, args: list[str], timeout: int = 60) -> dict[str, Any]:
        command = [self.executable, *args]
        if "--format" not in args:
            command_with_format = [*command, "--format", "json"]
        else:
            command_with_format = command
        first = self._run_once(command_with_format, timeout)
        if first["ok"]:
            return first
        if "--format" not in args:
            fallback = self._run_once(command, timeout)
            fallback["format_json_failed"] = first
            return fallback
        return first

    def run_with_input(self, args: list[str], input_text: str, timeout: int = 60) -> dict[str, Any]:
        command = [self.executable, *args]
        if "--format" not in args:
            command = [*command, "--format", "json"]
        return self._run_once(command, timeout, input_text=input_text)

    def _run_once(self, command: list[str], timeout: int, input_text: str | None = None) -> dict[str, Any]:
        try:
            proc = subprocess.run(
                command,
                input=input_text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                shell=False,
            )
            return {"ok": proc.returncode == 0, "returncode": proc.returncode, "command": command, "stdout": proc.stdout, "stderr": proc.stderr}
        except FileNotFoundError as exc:
            return {"ok": False, "returncode": -1, "command": command, "stdout": "", "stderr": str(exc)}
        except subprocess.TimeoutExpired as exc:
            return {"ok": False, "returncode": -2, "command": command, "stdout": exc.stdout or "", "stderr": f"timeout: {exc}"}
