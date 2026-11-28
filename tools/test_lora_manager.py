#!/usr/bin/env python3
"""Offline tests for the LoRA Manager boot stage (src/lora_manager.sh).

Runs the shipped launcher under bash with stubbed start.sh helpers and a fake
Python that records how the server would be started, checks the vendored
snapshot's checksums and provenance, pins the template.json opt-out rule
between the shell and boot_report.py, and, when `requests` is importable,
starts the real vendored server and fetches its page and status.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
VENDOR = REPO / "vendor" / "lora_manager"
CIVITAI_VENDOR = REPO / "vendor" / "civitai_downloader"
LAUNCHER = SRC / "lora_manager.sh"
SECRET = "civitai-CANARY-never-in-argv-0042"

sys.path.insert(0, str(SRC))
import boot_report  # noqa: E402

FAKE_PYTHON = r"""#!/usr/bin/env bash
if [ "$1" = "-c" ]; then
    exec python3 "$@"
fi
if [ "$1" = "-m" ] && [ "$2" = "pip" ]; then
    printf 'PIP %s\n' "$*" >> "$CAPTURE"
    exit "${PIP_RC:-0}"
fi
{
    printf 'ARGS %s\n' "$*"
    printf 'PYTHONPATH %s\n' "$PYTHONPATH"
    if [ "${CIVITAI_TOKEN:-}" = "$EXPECT_TOKEN" ]; then echo "TOKEN_ENV ok"; fi
} >> "$CAPTURE"
if [ "${FAKE_MODE:-listen}" = "crash" ]; then
    exit 1
fi
# Behave like the server: listen on the --port it was given (the last arg).
exec python3 -c '
import socket, sys, time
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", int(sys.argv[1])))
s.listen()
time.sleep(30)
' "${@: -1}"
"""

HARNESS = r"""
report_kv() { printf 'KV %s=%s\n' "$1" "$2" >> "$CAPTURE"; }
report_warn() { printf 'WARN %s\n' "$1" >> "$CAPTURE"; }
template_json_get() { printf '%s' "$TJ_VALUE"; }
_civitai_source_is_valid() { echo SOURCE_CHECK >> "$CAPTURE"; return "${SOURCE_RC:-0}"; }
_civitai_dependencies_ready() { return "${DEPS_RC:-0}"; }
prepare_civitai_downloader() { echo PREPARE_CALLED >> "$CAPTURE"; return 0; }
source "$LAUNCHER"
start_lora_manager
if [ -n "${LORA_MANAGER_PID:-}" ]; then
    kill "$LORA_MANAGER_PID" 2>/dev/null
    wait "$LORA_MANAGER_PID" 2>/dev/null
fi
true
"""


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.capture = self.tmp / "capture.log"
        self.fake = self.tmp / "python"
        self.fake.write_text(FAKE_PYTHON)
        self.fake.chmod(0o755)
        self.persist = self.tmp / "persist"

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_launcher(self, runtime=REPO, **env):
        base = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "CAPTURE": str(self.capture),
            "LAUNCHER": str(runtime / "src" / "lora_manager.sh"),
            "RUNTIME_DIR": str(runtime),
            "PERSIST_ROOT": str(self.persist),
            "CIVITAI_PYTHON": str(self.fake),
            "CIVITAI_VENDOR_DIR": str(runtime / "vendor" / "civitai_downloader"),
            "CIVITAI_REQUIREMENTS": str(
                runtime / "vendor" / "civitai_downloader" / "requirements.txt"
            ),
            "CIVITAI_TOKEN": SECRET,
            "EXPECT_TOKEN": SECRET,
            "TJ_VALUE": "",
        }
        base.update(env)
        result = subprocess.run(
            ["bash", "-c", HARNESS],
            env=base,
            capture_output=True,
            text=True,
            timeout=60,
        )
        captured = self.capture.read_text() if self.capture.exists() else ""
        self.assertNotIn(SECRET, result.stdout + result.stderr)
        return result, captured

    def test_default_launch(self):
        result, captured = self.run_launcher()
        self.assertEqual(result.returncode, 0, result.stderr)
        loras = self.persist / "models" / "loras"
        self.assertIn(
            f"ARGS {VENDOR}/lora_manager.py --loras-dir {loras} --port 8190",
            captured,
        )
        self.assertIn(f"PYTHONPATH {CIVITAI_VENDOR}", captured)
        self.assertIn("TOKEN_ENV ok", captured)
        self.assertIn("KV lora_manager=8190", captured)
        self.assertIn("SOURCE_CHECK", captured)
        # Never the shared pip install into ComfyUI's environment.
        self.assertNotIn("PREPARE_CALLED", captured)
        self.assertNotIn("PIP", captured)
        self.assertNotIn("WARN", captured)
        self.assertTrue(loras.is_dir())
        argv_line = next(line for line in captured.splitlines() if line.startswith("ARGS"))
        self.assertNotIn(SECRET, argv_line)
        self.assertIn("port 8190", result.stdout)

    def test_custom_port(self):
        _, captured = self.run_launcher(LORA_MANAGER_PORT="9001")
        self.assertIn("--port 9001", captured)
        self.assertIn("KV lora_manager=9001", captured)

    def test_bad_ports_warn_and_skip(self):
        for port in ("abc", "80", "8188", "8888", "70000", "8190; rm -rf /"):
            self.capture.unlink(missing_ok=True)
            _, captured = self.run_launcher(LORA_MANAGER_PORT=port)
            self.assertIn("WARN LORA_MANAGER_PORT=", captured, port)
            self.assertNotIn("ARGS", captured, port)

    def test_opt_out_matches_boot_report(self):
        for value in ("false", " False ", "FALSE", "fa lse", "true", "", "no", "0"):
            self.capture.unlink(missing_ok=True)
            _, captured = self.run_launcher(TJ_VALUE=value)
            launched = "ARGS" in captured
            # template_json_get prints the raw JSON scalar as text.
            self.assertEqual(
                launched, boot_report.lora_manager_enabled({"lora_manager": value}), value
            )
            if not launched:
                self.assertIn("KV lora_manager=off", captured)
                self.assertNotIn("SOURCE_CHECK", captured)
        self.assertFalse(boot_report.lora_manager_enabled({"lora_manager": False}))
        self.assertTrue(boot_report.lora_manager_enabled({}))

    def test_mismatched_requests_goes_to_a_private_target_dir(self):
        _, captured = self.run_launcher(DEPS_RC="1")
        pip = next(line for line in captured.splitlines() if line.startswith("PIP"))
        self.assertIn("--target /tmp/lora_manager_deps", pip)
        self.assertIn(f"PYTHONPATH /tmp/lora_manager_deps:{CIVITAI_VENDOR}", captured)
        self.assertIn("KV lora_manager=8190", captured)
        # Already prepared by CivitAI boot downloads: no install at all.
        self.capture.unlink()
        _, captured = self.run_launcher(DEPS_RC="1", CIVITAI_PREPARE_STATE="ready")
        self.assertNotIn("PIP", captured)
        self.assertIn(f"PYTHONPATH {CIVITAI_VENDOR}\n", captured)

    def test_downloader_failure_skips(self):
        _, captured = self.run_launcher(SOURCE_RC="1")
        self.assertIn("WARN LoRA Manager not started", captured)
        self.assertNotIn("ARGS", captured)
        self.capture.unlink()
        _, captured = self.run_launcher(DEPS_RC="1", PIP_RC="3")
        self.assertIn("installing its dependency failed", captured)
        self.assertNotIn("ARGS", captured)
        self.capture.unlink()
        _, captured = self.run_launcher(CIVITAI_PREPARE_STATE="failed")
        self.assertIn("WARN LoRA Manager not started", captured)
        self.assertNotIn("ARGS", captured)

    def test_server_that_dies_at_startup_is_not_reported(self):
        _, captured = self.run_launcher(FAKE_MODE="crash")
        self.assertIn("ARGS", captured)
        self.assertIn("WARN LoRA Manager exited at startup", captured)
        self.assertNotIn("KV lora_manager=", captured)

    def test_tampered_snapshot_is_refused(self):
        runtime = self.tmp / "runtime"
        shutil.copytree(SRC, runtime / "src")
        shutil.copytree(REPO / "vendor", runtime / "vendor")
        with (runtime / "vendor/lora_manager/lora_manager_static/app.js").open("a") as handle:
            handle.write("\n// changed\n")
        _, captured = self.run_launcher(runtime=runtime)
        self.assertIn("WARN LoRA Manager files are missing or invalid", captured)
        self.assertNotIn("ARGS", captured)


class SnapshotTests(unittest.TestCase):
    def test_checksums_cover_exactly_the_shipped_files(self):
        entries = {}
        for line in (VENDOR / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split()
            entries[name] = digest
        shipped = {
            path.relative_to(VENDOR).as_posix()
            for path in VENDOR.rglob("*")
            if path.is_file() and path.name not in {"SHA256SUMS", "UPSTREAM.md"}
        }
        self.assertEqual(set(entries), shipped)
        for name, digest in entries.items():
            self.assertEqual(
                hashlib.sha256((VENDOR / name).read_bytes()).hexdigest(), digest, name
            )

    def test_provenance_and_import(self):
        upstream = (VENDOR / "UPSTREAM.md").read_text()
        self.assertRegex(upstream, r"Source revision: `[0-9a-f]{40}`")
        source = (VENDOR / "lora_manager.py").read_text()
        self.assertIn("import download_with_aria as dwa", source)
        self.assertTrue((CIVITAI_VENDOR / "download_with_aria.py").is_file())


class StartShTests(unittest.TestCase):
    def test_launch_is_wired_after_prepare_and_before_downloads(self):
        text = (SRC / "start.sh").read_text()
        prepare = text.index("\nprepare_civitai_downloads_if_requested\n")
        source = text.index('source "$RUNTIME_DIR/src/lora_manager.sh"')
        start = text.index("\nstart_lora_manager\n")
        downloads = text.index('run_civitai_downloads "$PERSIST_ROOT"')
        self.assertLess(prepare, source)
        self.assertLess(source, start)
        self.assertLess(start, downloads)


class NoteAndReportTests(unittest.TestCase):
    def render(self, template):
        return boot_report.render_note(
            SRC / "note_civitai.md", None, {}, [], "", template=template
        )

    def test_note_mentions_the_page_only_when_enabled(self):
        enabled = self.render({})
        self.assertIn("LoRA Manager page", enabled)
        self.assertIn("port 8190", enabled)
        self.assertNotIn("IF-LORA-MANAGER", enabled)
        disabled = self.render({"lora_manager": False})
        self.assertNotIn("LoRA Manager", disabled)
        self.assertNotIn("8190", disabled)
        self.assertIn("wget", disabled)
        self.assertNotRegex(enabled, "[–—]")

    def test_report_row(self):
        self.assertEqual(
            boot_report.lora_manager_rows({"lora_manager": "8190", "pod_id": "abc123"}),
            [boot_report.row("LoRA page", "https://abc123-8190.proxy.runpod.net")],
        )
        self.assertEqual(boot_report.lora_manager_rows({"lora_manager": "off"}), [])
        self.assertEqual(boot_report.lora_manager_rows({}), [])


def requests_available() -> bool:
    try:
        import requests  # noqa: F401
    except ImportError:
        return False
    return True


@unittest.skipUnless(requests_available(), "requests is not installed")
class VendoredServerSmokeTest(unittest.TestCase):
    def test_server_serves_page_and_status(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                key: value
                for key, value in os.environ.items()
                if key not in {"CIVITAI_TOKEN", "civitai_token", "CIVITAI_API_KEY"}
            }
            env["PYTHONPATH"] = str(CIVITAI_VENDOR)
            process = subprocess.Popen(
                [
                    sys.executable,
                    str(VENDOR / "lora_manager.py"),
                    "--loras-dir",
                    tmp,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                deadline = time.monotonic() + 15
                while True:
                    try:
                        with opener.open(f"http://127.0.0.1:{port}/api/status", timeout=2) as r:
                            status = json.load(r)
                        break
                    except OSError:
                        if time.monotonic() > deadline or process.poll() is not None:
                            raise
                        time.sleep(0.2)
                self.assertEqual(status["token"], "none")
                with opener.open(f"http://127.0.0.1:{port}/", timeout=2) as r:
                    page = r.read().decode()
                self.assertIn("LoRA Manager", page)
                self.assertTrue(re.search(r'src="app\.js"', page))
            finally:
                process.terminate()
                process.wait(timeout=10)


if __name__ == "__main__":
    unittest.main(verbosity=1)
