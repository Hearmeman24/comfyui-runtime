# LoRA Manager provenance

- Source repository: https://github.com/Hearmeman24/CivitAI_Downloader
- Source revision: `fc703b434920ba8c7e87a6f512a8c4bc95c645d9`
- Source branch: `claude/eloquent-cerf-s81yaq`
- Merge state: merged to upstream `main` by PR #11 at `1c6eb98bf29124fd6e73a3e20f0f5067738dbe61`; the four files are identical at that commit
- Files: `lora_manager.py` and `lora_manager_static/{index.html,app.js,app.css}`, copied byte for byte; `SHA256SUMS` lists all four
- Imports: `download_with_aria` from `vendor/civitai_downloader/` (unchanged at `c48a41b4…`), placed on `PYTHONPATH` by `src/lora_manager.sh`
- Dependencies: none beyond the downloader's pinned `requests`

`app.css` is the committed Tailwind build from the upstream `ui/` directory; the
upstream `ui-css` CI job fails if it drifts from a fresh build.

Update these files only together, from one reviewed upstream revision: copy the
four files, regenerate `SHA256SUMS`, update the revision above, and run the
upstream offline suite plus `tools/test_lora_manager.py` here.

## License

The upstream README declares the project MIT licensed; see
`../civitai_downloader/LICENSE-NOTICE.md` for the exact available statement.
