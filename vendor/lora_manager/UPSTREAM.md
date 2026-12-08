# LoRA Manager provenance

- Source repository: https://github.com/Hearmeman24/CivitAI_Downloader
- Source revision: `ebe90fb073ea5cc210d6bd9935a4add63a58aece`
- Source branch: `main`
- Upstream CI: GitHub Actions `Test` passed at the source revision: https://github.com/Hearmeman24/CivitAI_Downloader/actions/runs/48047815874
- Files: `lora_manager.py` and `lora_manager_static/{index.html,app.js,app.css}`, copied byte for byte; `SHA256SUMS` lists all four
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
