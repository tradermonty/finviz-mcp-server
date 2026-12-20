"""Smoke-test the built application outside the checkout without real credentials."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def check(wheel: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        bindir = root / "bin"
        env = dict(
            os.environ,
            PIPX_HOME=str(root / "pipx"),
            PIPX_BIN_DIR=str(bindir),
            PIPX_MAN_DIR=str(root / "man"),
            PATH=str(bindir) + os.pathsep + os.environ["PATH"],
            PYTHON_DOTENV_DISABLED="1",
        )
        for key in ("PYTHONPATH", "FINVIZ_API_KEY", "EDGAR_USER_AGENT"):
            env.pop(key, None)

        def run(*args: str, **extra: str) -> str:
            result = subprocess.run(
                args,
                env={**env, **extra},
                cwd=root,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=240,
            )
            if "synthetic-pipx-key" in result.stdout:
                raise RuntimeError("CLI printed a credential")
            if result.returncode:
                raise RuntimeError(result.stdout)
            return result.stdout

        run(
            sys.executable,
            "-m",
            "pipx",
            "install",
            "--python",
            sys.executable,
            str(wheel.resolve()),
        )
        app = "finviz-mcp-server"
        config = root / "client.json"
        target = ("--client", "claude-desktop", "--config-path", str(config))
        run(app, "setup", *target, "--free")
        run(app, "doctor", *target, "--free")
        if "FINVIZ_API_KEY" in config.read_text():
            raise RuntimeError("Free setup stored a credential")
        run(
            app,
            "setup",
            *target,
            "--skip-validation",
            FINVIZ_API_KEY="synthetic-pipx-key",
        )
        entry = json.loads(config.read_text())["mcpServers"]["finviz"]
        if not Path(entry["command"]).samefile(bindir / app) or entry["args"]:
            raise RuntimeError("Client did not register the pipx command")
        run(entry["command"], "doctor", *target, "--skip-validation")
        run(app, "uninstall", *target)
        if "finviz" in json.loads(config.read_text())["mcpServers"]:
            raise RuntimeError("Uninstall failed")
        # Isolate both clients from the runner's real home. The installed
        # command must find the skill in the wheel without a source checkout.
        home = {"HOME": str(root), "USERPROFILE": str(root)}
        run(app, "install-skill", "--client", "codex", **home)
        run(app, "setup", "--client", "claude-code", "--with-skill", "--free", **home)
        run(app, "doctor", "--client", "claude-code", "--free", **home)
        source = Path(__file__).resolve().parents[1] / "skills" / "finviz-mcp"
        for client in (".agents", ".claude"):
            installed = root / client / "skills" / "finviz-mcp"
            for path in source.rglob("*.md"):
                copy = installed / path.relative_to(source)
                if copy.read_bytes() != path.read_bytes():
                    raise RuntimeError(f"Incorrect installed skill file: {path.name}")
        print("pipx install, setup, doctor, uninstall and skill installation passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
