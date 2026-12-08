#!/usr/bin/env python3
"""CivitAI downloader sync: CI gating, file-set guard, snapshot rewrite. No network."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sync_civitai_downloader as s

REPO = Path(__file__).resolve().parents[1]
SHA = "a" * 40
RUN_URL = "https://github.com/Hearmeman24/CivitAI_Downloader/actions/runs/1"
API = "/repos/Hearmeman24/CivitAI_Downloader"


def encoded(payload: bytes) -> dict:
    return {"encoding": "base64", "content": base64.b64encode(payload).decode()}


def upstream(files: dict[str, bytes], runs=None, static_names=None) -> dict:
    """Fake GitHub API answers for one upstream commit holding `files`."""
    if runs is None:
        runs = [{"name": "Test", "status": "completed", "conclusion": "success", "html_url": RUN_URL}]
    if static_names is None:
        static_names = ["app.css", "app.js", "index.html"]
    responses = {
        f"{API}/commits/main": {"sha": SHA},
        f"{API}/actions/runs?head_sha={SHA}&event=push&per_page=100": {"workflow_runs": runs},
        f"{API}/contents/lora_manager_static?ref={SHA}": [
            {"name": name, "type": "file"} for name in static_names
        ],
    }
    for path, payload in files.items():
        responses[f"{API}/contents/{path}?ref={SHA}"] = encoded(payload)
    return responses


def current_upstream_files() -> dict[str, bytes]:
    files = {}
    for directory, mapping in ((s.CIVITAI_DIR, s.CIVITAI_FILES), (s.LORA_DIR, s.LORA_FILES)):
        for name, source in mapping.items():
            files[source] = (REPO / "vendor" / directory / name).read_bytes()
    return files


class SyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.vendor = self.tmp / "vendor"
        shutil.copytree(REPO / "vendor", self.vendor)
        self.output = self.tmp / "github_output"
        patcher = mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(self.output)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_sync(self, responses: dict, apply: bool = True) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = s.main(["--apply"] if apply else [], get=responses.__getitem__, vendor=self.vendor)
        return code, out.getvalue()

    def outputs(self) -> dict[str, str]:
        if not self.output.exists():
            return {}
        return dict(line.split("=", 1) for line in self.output.read_text().splitlines())

    def test_identical_files_propose_nothing(self) -> None:
        before = {p: p.read_bytes() for p in self.vendor.rglob("*") if p.is_file()}
        code, out = self.run_sync(upstream(current_upstream_files()))
        self.assertEqual(code, 0)
        self.assertIn("current", out)
        self.assertEqual(self.outputs(), {})
        self.assertEqual(before, {p: p.read_bytes() for p in self.vendor.rglob("*") if p.is_file()})

    def test_changed_upstream_rewrites_both_snapshots_consistently(self) -> None:
        files = current_upstream_files()
        files["download_with_aria.py"] += b"\n# upstream change\n"
        files["lora_manager_static/app.js"] += b"\n// upstream change\n"
        code, out = self.run_sync(upstream(files))
        self.assertEqual(code, 0)
        self.assertIn(f"new {SHA}", out)
        outputs = self.outputs()
        self.assertEqual(outputs["sha"], SHA)
        self.assertEqual(outputs["run_url"], RUN_URL)
        self.assertEqual(
            outputs["changed"],
            "civitai_downloader/download_with_aria.py lora_manager/lora_manager_static/app.js",
        )
        for directory, mapping in ((s.CIVITAI_DIR, s.CIVITAI_FILES), (s.LORA_DIR, s.LORA_FILES)):
            root = self.vendor / directory
            sums = {}
            for line in (root / "SHA256SUMS").read_text().splitlines():
                digest, name = line.split()
                sums[name] = digest
            self.assertEqual(set(sums), set(mapping))
            for name, source in mapping.items():
                self.assertEqual((root / name).read_bytes(), files[source])
                self.assertEqual(hashlib.sha256(files[source]).hexdigest(), sums[name])
            upstream_md = (root / "UPSTREAM.md").read_text()
            self.assertIn(f"Source revision: `{SHA}`", upstream_md)
            self.assertIn(RUN_URL, upstream_md)
        civitai_md = (self.vendor / s.CIVITAI_DIR / "UPSTREAM.md").read_text()
        digest = hashlib.sha256(files["download_with_aria.py"]).hexdigest()
        self.assertIn(f"Vendored file SHA-256: `{digest}`", civitai_md)
        self.assertTrue((self.vendor / s.CIVITAI_DIR / "LICENSE-NOTICE.md").is_file())

    def test_without_apply_nothing_is_written(self) -> None:
        files = current_upstream_files()
        files["download_with_aria.py"] += b"\n# upstream change\n"
        before = (self.vendor / s.CIVITAI_DIR / "download_with_aria.py").read_bytes()
        code, _ = self.run_sync(upstream(files), apply=False)
        self.assertEqual(code, 0)
        self.assertEqual((self.vendor / s.CIVITAI_DIR / "download_with_aria.py").read_bytes(), before)

    def test_pending_or_failed_upstream_ci_proposes_nothing(self) -> None:
        files = current_upstream_files()
        files["download_with_aria.py"] += b"\n# upstream change\n"
        for runs, word in (
            ([], "pending"),
            ([{"name": "Test", "status": "in_progress", "conclusion": None}], "pending"),
            ([{"name": "Test", "status": "completed", "conclusion": "failure", "html_url": RUN_URL}], "did not pass"),
            ([{"name": "Other", "status": "completed", "conclusion": "success"}], "pending"),
        ):
            with self.subTest(runs=runs):
                code, out = self.run_sync(upstream(files, runs=runs))
                self.assertEqual(code, 0)
                self.assertIn(word, out)
                self.assertEqual(self.outputs(), {})

    def test_latest_attempt_of_a_rerun_decides(self) -> None:
        runs = [
            {"name": "Test", "status": "completed", "conclusion": "failure", "run_attempt": 1},
            {"name": "Test", "status": "completed", "conclusion": "success", "run_attempt": 2, "html_url": RUN_URL},
        ]
        self.assertEqual(s.ci_state(SHA, upstream({}, runs=runs).__getitem__), ("passed", RUN_URL))

    def test_new_static_file_upstream_is_refused(self) -> None:
        responses = upstream(current_upstream_files(), static_names=["app.css", "app.js", "index.html", "extra.js"])
        with self.assertRaisesRegex(s.SyncError, "src/lora_manager.sh"):
            self.run_sync(responses)

    def test_boot_check_rules_are_enforced_before_writing(self) -> None:
        for path, payload, message in (
            ("requirements.txt", b"requests>=2\n", "name==version"),
            ("download_with_aria.py", b"def broken(:\n", "does not compile"),
            ("lora_manager.py", b"import os\n", "download_with_aria"),
        ):
            with self.subTest(path=path):
                files = current_upstream_files()
                files[path] = payload
                with self.assertRaisesRegex(s.SyncError, message):
                    self.run_sync(upstream(files))
                self.assertNotEqual(
                    (self.vendor / s.CIVITAI_DIR / "requirements.txt").read_bytes(), b"requests>=2\n"
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
