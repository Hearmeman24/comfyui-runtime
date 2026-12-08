# CivitAI downloader provenance

- Source repository: https://github.com/Hearmeman24/CivitAI_Downloader
- Source revision: `ebe90fb073ea5cc210d6bd9935a4add63a58aece`
- Source branch: `main`
- Vendored file SHA-256: `9cccd2ff58f010fb75d86f88b5379a2d2320ffa174f9a329904903c4135a7615`
- Requirements SHA-256: `0d0d2938e5443f318fc97363f42cffe3309df1b718cc2bf713263a68cb7bbee5`
- Upstream CI: GitHub Actions `Test` passed at the source revision: https://github.com/Hearmeman24/CivitAI_Downloader/actions/runs/48047815874
- Dependency snapshot: `requirements.txt` from the same source revision
- Synced by: `tools/sync_civitai_downloader.py` (workflow `civitai-downloader-sync`)

`download_with_aria.py` and `requirements.txt` are copied byte-for-byte from the
revision above, together with `vendor/lora_manager/` from the same revision.
Update them only with `tools/sync_civitai_downloader.py --apply`, which takes
upstream `main` once its CI has passed and regenerates this record and
`SHA256SUMS`; the resulting pull request runs this repository's full
verification, and pods receive it only when `stable` moves.

## License

The upstream README at the source revision declares the project and canonical script to be MIT licensed. The upstream revision does not contain a standalone license file and GitHub does not detect a repository license. `LICENSE-NOTICE.md` preserves exactly that available licensing statement without inventing a copyright notice that upstream did not provide.
