"""Tests for base-image VS Code metadata inheritance (e.g. C++17 + clangd)."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from pokeymans import BaseImageRef, DevConfig, LogMountConfig, PodMode, PokeyConfig
from pokeymans.base_images import BaseImageRegistry
from pokeymans.config import dump_config, load_config
from pokeymans.modes import DevModeController


def _init_cpp17_catalog_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "base-images"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "tester"], cwd=repo_dir, check=True)

    (repo_dir / "catalog.yaml").write_text(
        'version: "1"\n'
        'branch: "base-images"\n'
        "images:\n"
        '  - name: "ubuntu24-cpp17"\n'
        '    tag: "latest"\n'
        '    description: "Ubuntu 24.04 + C++17 + clangd"\n'
        '    dockerfile: "images/ubuntu24-cpp17/Dockerfile"\n'
        '    os: "ubuntu:24.04"\n'
        "    tags: [ubuntu, cpp, cpp17, clangd]\n"
        "    vscode_extensions:\n"
        "      - llvm-vs-code-extensions.vscode-clangd\n"
        "      - ms-vscode.cmake-tools\n"
        "      - vadimcn.vscode-lldb\n"
        "    vscode_settings:\n"
        '      clangd.path: "/usr/bin/clangd"\n'
        '      C_Cpp.intelliSenseEngine: "disabled"\n'
        '      cmake.generator: "Ninja"\n',
        encoding="utf-8",
    )
    df = repo_dir / "images/ubuntu24-cpp17/Dockerfile"
    df.parent.mkdir(parents=True, exist_ok=True)
    df.write_text("FROM ubuntu:24.04\n", encoding="utf-8")

    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "add cpp17"], cwd=repo_dir, check=True, capture_output=True)


class TestCpp17BaseAndDevcontainerInheritance(unittest.TestCase):
    def test_devcontainer_inherits_clangd_extensions_and_settings_from_base_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = root / "remote-base-images"
            _init_cpp17_catalog_repo(remote)

            mock_docker = MagicMock()
            mock_docker.image_exists.return_value = True

            registry = BaseImageRegistry(
                repo_url=str(remote),
                branch="base-images",
                cache_dir=root / "cache",
                docker=mock_docker,
            )

            cfg = PokeyConfig(
                name="cpp-app",
                mode=PodMode.DEV,
                base=BaseImageRef(
                    name="ubuntu24-cpp17",
                    tag="latest",
                    repo_url=str(remote),
                    branch="base-images",
                ),
                logging=LogMountConfig(
                    enabled=True,
                    host_dir=str(root / "logs" / "${pod-name}"),
                    container_dir="/var/log/${pod-name}",
                ),
                dev=DevConfig(
                    workspace_host=".",
                    workspace_container="/workspace",
                    remote_user="dev",
                    vscode_extensions=[
                        "llvm-vs-code-extensions.vscode-clangd",  # duplicate -> deduplicated
                        "eamodio.gitlens",
                    ],
                    vscode_settings={
                        "cmake.generator": "Unix Makefiles",  # overrides base default
                    },
                ),
                config_dir=root,
            )

            dev = DevModeController(docker=mock_docker, registry=registry)
            dc_path = dev.init_devcontainer(cfg, project_dir=root)
            dc = json.loads(dc_path.read_text(encoding="utf-8"))

            self.assertEqual(dc["image"], "pokeymans-base/ubuntu24-cpp17:latest")
            vscode = dc["customizations"]["vscode"]
            self.assertEqual(
                vscode["extensions"],
                [
                    "llvm-vs-code-extensions.vscode-clangd",
                    "ms-vscode.cmake-tools",
                    "vadimcn.vscode-lldb",
                    "eamodio.gitlens",
                ],
            )
            self.assertEqual(vscode["settings"]["clangd.path"], "/usr/bin/clangd")
            self.assertEqual(vscode["settings"]["C_Cpp.intelliSenseEngine"], "disabled")
            self.assertEqual(vscode["settings"]["cmake.generator"], "Unix Makefiles")

    def test_dev_vscode_settings_yaml_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "pokey.yaml"
            cfg = PokeyConfig(
                name="cpp-demo",
                mode=PodMode.DEV,
                base=BaseImageRef(name="ubuntu24-cpp17"),
                dev=DevConfig(
                    remote_user="dev",
                    vscode_extensions=["llvm-vs-code-extensions.vscode-clangd"],
                    vscode_settings={"clangd.path": "/usr/bin/clangd"},
                ),
            )
            dump_config(cfg, p)
            loaded = load_config(p)
            self.assertEqual(loaded.dev.vscode_settings, {"clangd.path": "/usr/bin/clangd"})
            self.assertEqual(loaded.dev.vscode_extensions, ["llvm-vs-code-extensions.vscode-clangd"])


if __name__ == "__main__":
    unittest.main()
