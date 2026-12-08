#!/usr/bin/env python3
"""Keep vendor/civitai_downloader and vendor/lora_manager at CivitAI_Downloader main.

  sync_civitai_downloader.py           print "current", "pending", or "new <sha>"
  sync_civitai_downloader.py --apply   also rewrite both vendor snapshots

The upstream head of `main` is taken only once its GitHub Actions `Test` run
on that commit has passed; while it runs this prints "pending" and changes
nothing, so the next scheduled run picks it up. Both snapshots always move
together to one upstream revision (the LoRA Manager imports the downloader).
--apply copies the files byte for byte, regenerates both SHA256SUMS and both
UPSTREAM.md, and validates what the boot checks in src/civitai_downloads.sh
and src/lora_manager.sh will demand. Nothing changes when the file contents
already match, whatever revision UPSTREAM.md records.

Writes GITHUB_OUTPUT keys sha/short/run_url/changed when there is something to
propose, so the scheduled workflow can branch, commit and open the PR. Stdlib
only.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

UPSTREAM = "Hearmeman24/CivitAI_Downloader"
UPSTREAM_URL = f"https://github.com/{UPSTREAM}"
BRANCH = "main"
CI_WORKFLOW = "Test"
REPO = Path(__file__).resolve().parents[1]
VENDOR = REPO / "vendor"
CIVITAI_DIR = "civitai_downloader"
LORA_DIR = "lora_manager"

# vendor path -> upstream path. The LoRA Manager set must match the list that
# src/lora_manager.sh accepts at boot; a new upstream file needs that changed
# first, so it is refused here rather than shipped unchecked.
CIVITAI_FILES = {
    "download_with_aria.py": "download_with_aria.py",
    "requirements.txt": "requirements.txt",
}
LORA_FILES = {
    "lora_manager.py": "lora_manager.py",
    "lora_manager_static/app.css": "lora_manager_static/app.css",
    "lora_manager_static/app.js": "lora_manager_static/app.js",
    "lora_manager_static/index.html": "lora_manager_static/index.html",
}
REQUIREMENT_RE = re.compile(r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+")
REVISION_RE = re.compile(r"Source revision: `([0-9a-f]{40})`")


class SyncError(RuntimeError):
    pass


def _get(path: str):
    req = urllib.request.Request("https://api.github.com" + path)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "civitai-downloader-sync")
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def upstream_head(get=_get) -> str:
    return get(f"/repos/{UPSTREAM}/commits/{BRANCH}")["sha"]


def ci_state(sha: str, get=_get) -> tuple[str, str]:
    """Return ("passed"|"pending"|"failed", run URL) for the push `Test` run."""
    runs = get(
        f"/repos/{UPSTREAM}/actions/runs?head_sha={sha}&event=push&per_page=100"
    ).get("workflow_runs", [])
    runs = [r for r in runs if r.get("name") == CI_WORKFLOW]
    if not runs:
        return "pending", ""
    run = max(runs, key=lambda r: r.get("run_attempt", 1))
    if run.get("status") != "completed":
        return "pending", run.get("html_url", "")
    if run.get("conclusion") == "success":
        return "passed", run.get("html_url", "")
    return "failed", run.get("html_url", "")


def fetch_files(sha: str, get=_get) -> dict[str, dict[str, bytes]]:
    static = get(f"/repos/{UPSTREAM}/contents/lora_manager_static?ref={sha}")
    upstream_static = {
        f"lora_manager_static/{item['name']}"
        for item in static
        if item.get("type") == "file"
    }
    expected_static = {p for p in LORA_FILES.values() if "/" in p}
    if upstream_static != expected_static:
        raise SyncError(
            "upstream lora_manager_static/ now holds "
            f"{sorted(upstream_static)}, but src/lora_manager.sh accepts only "
            f"{sorted(expected_static)}; update the boot check and LORA_FILES first"
        )

    def content(path: str) -> bytes:
        data = get(f"/repos/{UPSTREAM}/contents/{path}?ref={sha}")
        if data.get("encoding") != "base64":
            raise SyncError(f"unexpected encoding for {path}")
        return base64.b64decode(data["content"])

    return {
        CIVITAI_DIR: {name: content(src) for name, src in CIVITAI_FILES.items()},
        LORA_DIR: {name: content(src) for name, src in LORA_FILES.items()},
    }


def validate(files: dict[str, dict[str, bytes]]) -> None:
    civitai, lora = files[CIVITAI_DIR], files[LORA_DIR]
    for name, payload in (
        ("download_with_aria.py", civitai["download_with_aria.py"]),
        ("lora_manager.py", lora["lora_manager.py"]),
    ):
        try:
            compile(payload, name, "exec")
        except SyntaxError as exc:
            raise SyncError(f"upstream {name} does not compile: {exc}") from exc
    requirement = civitai["requirements.txt"].decode("utf-8").strip()
    if not REQUIREMENT_RE.fullmatch(requirement):
        raise SyncError(
            f"upstream requirements.txt is {requirement!r}; the boot check in "
            "src/civitai_downloads.sh accepts exactly one name==version pin"
        )
    if b"import download_with_aria as dwa" not in lora["lora_manager.py"]:
        raise SyncError("upstream lora_manager.py no longer imports download_with_aria")


def recorded_revision(vendor: Path = VENDOR) -> str | None:
    text = (vendor / CIVITAI_DIR / "UPSTREAM.md").read_text(encoding="utf-8")
    match = REVISION_RE.search(text)
    return match.group(1) if match else None


def changed_files(
    files: dict[str, dict[str, bytes]], vendor: Path = VENDOR
) -> list[str]:
    changed = []
    for directory, entries in files.items():
        for name, payload in entries.items():
            path = vendor / directory / name
            if not path.is_file() or path.read_bytes() != payload:
                changed.append(f"{directory}/{name}")
    return changed


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sums(entries: dict[str, bytes]) -> str:
    return "".join(f"{_sha(entries[name])}  {name}\n" for name in sorted(entries))


def civitai_upstream_md(sha: str, run_url: str, entries: dict[str, bytes]) -> str:
    return f"""# CivitAI downloader provenance

- Source repository: {UPSTREAM_URL}
- Source revision: `{sha}`
- Source branch: `{BRANCH}`
- Vendored file SHA-256: `{_sha(entries["download_with_aria.py"])}`
- Requirements SHA-256: `{_sha(entries["requirements.txt"])}`
- Upstream CI: GitHub Actions `{CI_WORKFLOW}` passed at the source revision: {run_url}
- Dependency snapshot: `requirements.txt` from the same source revision
- Synced by: `tools/sync_civitai_downloader.py` (workflow `civitai-downloader-sync`)

`download_with_aria.py` and `requirements.txt` are copied byte-for-byte from the
revision above, together with `vendor/lora_manager/` from the same revision.
Update them only with `tools/sync_civitai_downloader.py --apply`, which takes
upstream `{BRANCH}` once its CI has passed and regenerates this record and
`SHA256SUMS`; the resulting pull request runs this repository's full
verification, and pods receive it only when `stable` moves.

## License

The upstream README at the source revision declares the project and canonical script to be MIT licensed. The upstream revision does not contain a standalone license file and GitHub does not detect a repository license. `LICENSE-NOTICE.md` preserves exactly that available licensing statement without inventing a copyright notice that upstream did not provide.
"""


def lora_upstream_md(sha: str, run_url: str, entries: dict[str, bytes]) -> str:
    return f"""# LoRA Manager provenance

- Source repository: {UPSTREAM_URL}
- Source revision: `{sha}`
- Source branch: `{BRANCH}`
- Upstream CI: GitHub Actions `{CI_WORKFLOW}` passed at the source revision: {run_url}
- Files: `lora_manager.py` and `lora_manager_static/{{index.html,app.js,app.css}}`, copied byte for byte; `SHA256SUMS` lists all four
- Imports: `download_with_aria` from `vendor/civitai_downloader/` (same source revision), placed on `PYTHONPATH` by `src/lora_manager.sh`
- Dependencies: none beyond the downloader's pinned `requests`
- Synced by: `tools/sync_civitai_downloader.py` (workflow `civitai-downloader-sync`)

`app.css` is the committed Tailwind build from the upstream `ui/` directory; the
upstream `ui-css` CI job fails if it drifts from a fresh build.

Update these files only with `tools/sync_civitai_downloader.py --apply`, which
moves them together with `vendor/civitai_downloader/` to one upstream revision
whose CI has passed and regenerates `SHA256SUMS` and this record.

## License

The upstream README declares the project MIT licensed; see
`../civitai_downloader/LICENSE-NOTICE.md` for the exact available statement.
"""


def apply(
    sha: str, run_url: str, files: dict[str, dict[str, bytes]], vendor: Path = VENDOR
) -> None:
    for directory, entries in files.items():
        for name, payload in entries.items():
            path = vendor / directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        (vendor / directory / "SHA256SUMS").write_text(_sums(entries), encoding="utf-8")
    (vendor / CIVITAI_DIR / "UPSTREAM.md").write_text(
        civitai_upstream_md(sha, run_url, files[CIVITAI_DIR]), encoding="utf-8"
    )
    (vendor / LORA_DIR / "UPSTREAM.md").write_text(
        lora_upstream_md(sha, run_url, files[LORA_DIR]), encoding="utf-8"
    )


def main(argv: list[str] | None = None, get=_get, vendor: Path = VENDOR) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    sha = upstream_head(get)
    state, run_url = ci_state(sha, get)
    if state == "pending":
        print(f"pending: upstream {BRANCH} {sha[:12]} has no finished {CI_WORKFLOW} run yet")
        return 0
    if state == "failed":
        # A warning, not a failure: an hourly red run would page about the
        # upstream repo, whose own CI already reports it. Nothing is proposed.
        print(
            f"::warning::upstream {BRANCH} {sha[:12]} {CI_WORKFLOW} did not pass "
            f"({run_url}); not syncing"
        )
        return 0

    files = fetch_files(sha, get)
    validate(files)
    changed = changed_files(files, vendor)
    if not changed:
        print(f"current: vendored files match upstream {BRANCH} {sha[:12]}")
        return 0
    previous = recorded_revision(vendor) or "unknown"
    print(f"new {sha} (vendored {previous}); changed: {', '.join(changed)}")
    if args.apply:
        apply(sha, run_url, files, vendor)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(
                f"sha={sha}\nshort={sha[:12]}\nprevious={previous}\n"
                f"run_url={run_url}\nchanged={' '.join(changed)}\n"
            )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)
