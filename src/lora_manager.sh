#!/usr/bin/env bash
# LoRA Manager: a web page on port 8190 (LORA_MANAGER_PORT) for downloading
# LoRAs from CivitAI, Hugging Face or any .safetensors link, and browsing the
# LoRAs already on the volume. Sourced by start.sh right after the CivitAI
# downloader is prepared, so it reuses that vendored, checksummed downloader
# and installs nothing into the shared environment (see LORA_MANAGER_DEPS).
#
# Requires (from start.sh or civitai_downloads.sh): RUNTIME_DIR, PERSIST_ROOT,
# CIVITAI_PYTHON, CIVITAI_VENDOR_DIR, CIVITAI_REQUIREMENTS,
# _civitai_source_is_valid, _civitai_dependencies_ready, report_kv,
# report_warn, template_json_get.
#
# Opt out per template with "lora_manager": false in template.json, the same
# rule as "jupyter": whitespace and case ignored, only "false" disables. A
# failure here warns and never stops the boot.

LORA_MANAGER_DIR="$RUNTIME_DIR/vendor/lora_manager"
LORA_MANAGER_LOG="/tmp/lora_manager.log"
# Private home for the downloader's pinned requests when the interpreter has a
# different version: the page must never change ComfyUI's own environment.
LORA_MANAGER_DEPS="/tmp/lora_manager_deps"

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
    # The vendored downloader the page imports must be intact.
    if [ "${CIVITAI_PREPARE_STATE:-}" = "failed" ] || ! _civitai_source_is_valid; then
        _lora_manager_warn "LoRA Manager not started: the CivitAI downloader it uses is missing or invalid"
        return 0
    fi
    # Its pinned requests: use the interpreter's if it already matches (always
    # true after CivitAI boot downloads prepared it). Otherwise install the pin
    # into a private --target directory on this server's PYTHONPATH only, so
    # ComfyUI and custom nodes keep whatever requests they had.
    local python_path="$CIVITAI_VENDOR_DIR"
    if [ "${CIVITAI_PREPARE_STATE:-}" != "ready" ] && ! _civitai_dependencies_ready; then
        if ! "$CIVITAI_PYTHON" -m pip install --disable-pip-version-check --quiet \
            --target "$LORA_MANAGER_DEPS" --requirement "$CIVITAI_REQUIREMENTS" \
            > /tmp/lora_manager_dependencies.log 2>&1; then
            _lora_manager_warn "LoRA Manager not started: installing its dependency failed (see /tmp/lora_manager_dependencies.log)"
            return 0
        fi
        python_path="$LORA_MANAGER_DEPS:$CIVITAI_VENDOR_DIR"
    fi

    loras_dir="$PERSIST_ROOT/models/loras"
    mkdir -p "$loras_dir"
    # The token reaches the server through its environment (CIVITAI_TOKEN, set
    # by resolve_civitai_env), never through argv or this log.
    PYTHONPATH="$python_path" nohup "$CIVITAI_PYTHON" \
        "$LORA_MANAGER_DIR/lora_manager.py" \
        --loras-dir "$loras_dir" --port "$port" \
        > "$LORA_MANAGER_LOG" 2>&1 < /dev/null &
    # shellcheck disable=SC2034  # read by callers that want to wait or stop it
    LORA_MANAGER_PID=$!

    # Report the page only once it answers, so the deployment report never
    # advertises a URL for a server that died at startup (port taken, crash).
    local _
    for _ in $(seq 1 40); do
        if ! kill -0 "$LORA_MANAGER_PID" 2>/dev/null; then
            _lora_manager_warn "LoRA Manager exited at startup (see $LORA_MANAGER_LOG)"
            return 0
        fi
        if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
            echo "🧩 LoRA Manager is running on port $port (log: $LORA_MANAGER_LOG)"
            report_kv lora_manager "$port"
            return 0
        fi
        sleep 0.25
    done
    _lora_manager_warn "LoRA Manager did not open port $port within 10 seconds (see $LORA_MANAGER_LOG)"
}
