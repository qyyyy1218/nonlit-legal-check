# Windows portable edition: reproducible build structure

This edition provides the local Windows workbench, Excel matrix import, supported official public queries with installed Edge, and Excel/PDF/standard PNG/JPEG image workpaper export. Word `.docx`, user MCP, encrypted PDF operations requiring cryptography, the optional PyMuPDF manual-PDF attachment validator, and AVIF are deliberately not shipped. The complete source edition preserves optional user-installed components. No external access checks are bypassed.

## Build on Windows 10 or 11 x64

1. Use official Python 3.14.3 (x64) with Tk, and an independent clean virtual environment. Install only `packaging/requirements-build-public-win-x64.lock.txt` from official PyPI:

   ```powershell
   py -3.14 -m venv .build-public-venv
   .\.build-public-venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple --only-binary=:all: -r packaging/requirements-build-public-win-x64.lock.txt
   .\.build-public-venv\Scripts\python.exe -m pip check
   ```

2. Do not run Playwright browser installation: the official driver shipped in its wheel is bundled, and system Microsoft Edge is used. Use the user's installed Microsoft Visual C++ v14 x64 redistributable from Microsoft's official download page. System UCRT/APISet and VC DLLs are not redistributed.

   ```powershell
   .\.build-public-venv\Scripts\python.exe -m PyInstaller --noconfirm --distpath .build-public/dist --workpath .build-public/work packaging/windows_public_bundle.spec
   .\.build-public-venv\Scripts\python.exe packaging/package_public.py . .build-public/dist/nonlit-legal-check-win-x64 .build-public/nonlit-legal-check-win-x64.zip
   ```

3. `public-license-material/` contains the original pinned native dependency notices captured from official sources, with provenance/hashes in `UPSTREAM-LICENSE-MANIFEST.json`. The packaging script verifies presence of actual wheel notices, Node/Playwright notices, omission of unshipped native optional packages and system runtime DLLs, x64 PE GUI/worker subsystem, manifest and ZIP CRC. Preserve the release's upstream licenses, application LICENSE/NOTICE, and disclose that the binary is unsigned; state Microsoft Distributable Code terms on the download page as described in the shipped file.

4. Test by extracting a clean ZIP into a new directory with no Python on PATH. Use a Windows 10/11 machine with supported Edge and official VC Redistributable installed. Confirm actual double-click GUI startup, no command window, DPI clarity, `doctor --json --require gui --require xlsx-import --require matrix-auto`, refusal if no scope confirmation, synthetic Excel import/export, actual public-source supported site query and per-page print timestamp, PDF evidence SHA and combined pages. Confirm `doctor --require mcp` or `--require word-report` returns unavailable. Do not claim a fresh Windows machine was tested merely because PATH was sanitized on an existing host.

5. Do not include customer data, credentials, real evidence samples, test logs, private files, proprietary competitor materials or actual operator files in release archives. Verify the source tag/commit and binary SHA-256 when publishing. No signing is included; license verification is not a universal legal/security/FTO opinion.

Official sources: [PyInstaller exception](https://pyinstaller.org/en/stable/license.html), [VC Runtime](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist), [UCRT deployment](https://learn.microsoft.com/cpp/windows/universal-crt-deployment), [CPython build dependency versions](https://github.com/python/cpython/blob/v3.14.3/PCbuild/get_externals.bat), [Playwright packaging](https://playwright.dev/python/docs/library). This is a reproducible build structure with pinned versions, not a claim of byte-for-byte reproducibility across Windows machines.
