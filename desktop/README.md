# VOX desktop shell (Tauri v2 + Rust)

A frameless native window with a custom sapphire/gold header that
loads the Python backend UI at `http://127.0.0.1:8766/`. The shell
spawns `uvicorn` from the repo's `.venv` and kills it on close.

## Develop

```powershell
cd desktop
npm install
npm run dev      # cargo run -- tauri dev
```

Prerequisites: Rust 1.75+, Node 22, WebView2 (ships with Win11),
repo `.venv` with backend deps installed (`scripts/setup_venv.bat`).

## Build installer (NSIS)

```powershell
cd desktop
npm run build    # -> src-tauri/target/release/bundle/nsis/VOX_*_x64-setup.exe
```

## Updater (GitHub Releases)

`tauri-plugin-updater` checks
`https://github.com/TheAlexPG/ua_asistant/releases/latest/download/latest.json`
and installs signed NSIS updates passively.

Signing keypair (generated locally, never committed):

- public key: `desktop/src-tauri/tauri.conf.json` → `plugins.updater.pubkey`
- private key: `desktop/.tauri/ua-assistant.key` (gitignored) +
  password `vox-signing` (local dev only — rotate before a public release)

Set GitHub repo secrets (from a terminal in the repo root):

```powershell
Get-Content desktop\.tauri\ua-assistant.key -Raw | gh secret set TAURI_SIGNING_PRIVATE_KEY
gh secret set TAURI_SIGNING_PRIVATE_KEY_PASSWORD --body "vox-signing"
```

Then tag a release:

```powershell
git tag v0.1.0
git push origin v0.1.0   # triggers .github/workflows/release.yml
```

## Known limitation (alpha)

The shell expects a repo checkout + `.venv`. For standalone
distribution, package `backend/` with PyInstaller into a sidecar
(`externalBin: binaries/backend-x86_64-pc-windows-msvc`) and switch
`spawn_backend()` in `src-tauri/src/lib.rs` to `tauri-plugin-shell`.
