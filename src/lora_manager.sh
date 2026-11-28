#!/usr/bin/env bash
# LoRA Manager: a web page on port 8190 (LORA_MANAGER_PORT) for downloading
# LoRAs from CivitAI, Hugging Face or any .safetensors link, and browsing the
# LoRAs already on the volume. Sourced by start.sh right after the CivitAI
# downloader is prepared, so it reuses that vendored, checksummed downloader
# and its pinned dependency, and owns pip only at that exclusive point.
#
# Requires (from start.sh or civitai_downloads.sh): RUNTIME_DIR, PERSIST_ROOT,
# CIVITAI_PYTHON, CIVITAI_VENDOR_DIR, prepare_civitai_downloader, report_kv,
# report_warn, template_json_get.
#
# Opt out per template with "lora_manager": false in template.json, the same
# rule as "jupyter": whitespace and case ignored, only "false" disables. A
# failure here warns and never stops the boot.

LORA_MANAGER_DIR="$RUNTIME_DIR/vendor/lora_manager"
LORA_MANAGER_LOG="/tmp/lora_manager.log"

_lora_manager_warn() {
    echo "⚠️  $1"
    report_warn "$1"
}

_lora_manager_source_is_valid() {
    "$CIVITAI_PYTHON" -c '
import hashlib
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
expected = {"lora_manager.py", "lora_manager_static/app.css",
            "lora_manager_static/app.js", "lora_manager_static/index.html"}
entries = {}
for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    parts = line.split()
    if len(parts) != 2 or parts[1] in entries:
        raise SystemExit(1)
    entries[parts[1]] = parts[0]
if set(entries) != expected:
    raise SystemExit(1)
for name, digest in entries.items():
    path = root / name
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise SystemExit(1)
compile((root / "lora_manager.py").read_bytes(), "lora_manager.py", "exec")
' "$LORA_MANAGER_DIR" > /tmp/lora_manager_validation.log 2>&1
}

start_lora_manager() {
    local enabled port loras_dir
    enabled="$(template_json_get lora_manager | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]')"
    if [ "$enabled" = "false" ]; then
        echo "🧩 LoRA Manager is disabled for this template (\"lora_manager\": false in template.json)."
        report_kv lora_manager "off"
        return 0
    fi

    port="${LORA_MANAGER_PORT:-8190}"
    if ! [[ "$port" =~ ^[0-9]+$ ]] || [ "$port" -lt 1024 ] || [ "$port" -gt 65535 ] \
        || [ "$port" = "8188" ] || [ "$port" = "8888" ]; then
        _lora_manager_warn "LORA_MANAGER_PORT=$port is not a free port between 1024 and 65535; LoRA Manager not started"
        return 0
    fi

    if ! _lora_manager_source_is_valid; then
        _lora_manager_warn "LoRA Manager files are missing or invalid at $LORA_MANAGER_DIR; LoRA Manager not started"
        return 0
    fi
    # Validates the vendored downloader the page imports and installs its pinned
    # requests version if needed. A no-op when CivitAI boot downloads already did it.
    if [ "${CIVITAI_PREPARE_STATE:-}" = "failed" ] || ! prepare_civitai_downloader; then
        _lora_manager_warn "LoRA Manager not started: the CivitAI downloader it uses could not be prepared"
        return 0
    fi

    loras_dir="$PERSIST_ROOT/models/loras"
    mkdir -p "$loras_dir"
    # The token reaches the server through its environment (CIVITAI_TOKEN, set
    # by resolve_civitai_env), never through argv or this log.
    PYTHONPATH="$CIVITAI_VENDOR_DIR" nohup "$CIVITAI_PYTHON" \
        "$LORA_MANAGER_DIR/lora_manager.py" \
        --loras-dir "$loras_dir" --port "$port" \
        > "$LORA_MANAGER_LOG" 2>&1 < /dev/null &
    # shellcheck disable=SC2034  # read by callers that want to wait or stop it
    LORA_MANAGER_PID=$!
    echo "🧩 LoRA Manager starting on port $port (log: $LORA_MANAGER_LOG)"
    report_kv lora_manager "$port"
}
