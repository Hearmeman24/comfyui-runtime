# LoRA Manager provenance

- Source repository: https://github.com/Hearmeman24/CivitAI_Downloader
- Source revision: `1f436ffc84a1378d48d85f0674ffc7ade808f056`
- Source branch: `claude/eloquent-cerf-s81yaq` (not yet merged to upstream `main`)
- Files: `lora_manager.py` and `lora_manager_static/{index.html,app.js,app.css}`, copied byte for byte; `SHA256SUMS` lists all four
- Imports: `download_with_aria` from `vendor/civitai_downloader/` (unchanged at `c48a41b4…`), placed on `PYTHONPATH` by `src/lora_manager.sh`
- Dependencies: none beyond the downloader's pinned `requests`

`app.css` is the committed Tailwind build from the upstream `ui/` directory; the
upstream `ui-css` CI job fails if it drifts from a fresh build.

Update these files only together, from one reviewed upstream revision: copy the
four files, regenerate `SHA256SUMS`, update the revision above, and run the
upstream offline suite plus `tools/test_lora_manager.py` here. Replace the branch
line with the upstream merge commit once the upstream pull request merges.

## License

The upstream README declares the project MIT licensed; see
`../civitai_downloader/LICENSE-NOTICE.md` for the exact available statement.
