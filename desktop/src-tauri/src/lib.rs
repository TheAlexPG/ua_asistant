//! VOX desktop shell: spawns the Python backend (uvicorn :8766),
//! opens a frameless window with an injected custom header, and
//! kills the backend child on exit. Release builds will swap the
//! .venv python spawn for a PyInstaller sidecar (see desktop/README.md).

use std::net::TcpStream;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;

use tauri::{AppHandle, Manager, RunEvent, WebviewWindow};

pub struct BackendState(pub Mutex<Option<Child>>);

fn find_repo_root() -> Option<PathBuf> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd);
    }
    if let Ok(exe) = std::env::current_exe() {
        candidates.push(exe.parent()?.to_path_buf());
    }
    for start in candidates {
        for ancestor in start.ancestors() {
            if ancestor.join("backend/vox/server.py").exists() {
                return Some(ancestor.to_path_buf());
            }
        }
    }
    None
}

fn spawn_backend(root: &std::path::Path) -> Option<Child> {
    let python = root.join(".venv/Scripts/python.exe");
    let python = if python.exists() {
        python.to_string_lossy().into_owned()
    } else {
        "python".to_string()
    };
    let mut cmd = Command::new(&python);
    cmd.args([
        "-m",
        "uvicorn",
        "vox.server:create_app",
        "--factory",
        "--host",
        "127.0.0.1",
        "--port",
        "8766",
    ])
    .env("PYTHONPATH", root.join("backend"))
    .env("PYTHONUTF8", "1")
    .env("KMP_DUPLICATE_LIB_OK", "TRUE")
    .env("OMP_NUM_THREADS", "8")
    .current_dir(root)
    .stdin(Stdio::null())
    .stdout(Stdio::null())
    .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW
    }
    match cmd.spawn() {
        Ok(child) => Some(child),
        Err(e) => {
            eprintln!("[vox-shell] backend spawn failed: {e}");
            None
        }
    }
}

fn kill_backend(state: &BackendState) {
    let mut guard = state.0.lock().unwrap();
    if let Some(mut child) = guard.take() {
        let _ = child.kill();
        let _ = child.wait();
    }
}

/// Custom header injected into the backend page (Tauri v2 has no
/// per-window initialization_script in tauri.conf.json, so we eval it
/// once the backend answers). Draggable, sapphire/gold, min/max/close.
const HEADER_SCRIPT: &str = r#"
(function injectVoxHeader(){
  if(location.hostname!=='127.0.0.1' && location.hostname!=='localhost') return;
  if(!document.body){ setTimeout(injectVoxHeader, 200); return; }
  if(document.getElementById('vox-titlebar')) return;
  var bar=document.createElement('div'); bar.id='vox-titlebar';
  bar.setAttribute('data-tauri-drag-region','');
  bar.style.cssText='position:fixed;top:0;left:0;right:0;height:48px;z-index:9999;display:flex;align-items:center;gap:14px;padding:0 14px;background:linear-gradient(90deg,#050914,#0A1A3E 55%,#050914);border-bottom:1px solid rgba(212,175,55,.45);box-shadow:0 6px 24px rgba(0,0,0,.45);user-select:none';
  bar.innerHTML='<span style="font-family:Cinzel,Georgia,serif;font-weight:700;letter-spacing:.34em;color:#F5D97E;text-shadow:0 0 14px rgba(212,175,55,.55)">VOX</span><span style="font-size:11px;letter-spacing:.14em;color:#A9B4D0;text-transform:uppercase">local assistant · sapphire &amp; gold</span><span style="flex:1"></span>';
  [['\u2014','win_min'],['\u25A1','win_max'],['\u00D7','win_close']].forEach(function(b){
    var btn=document.createElement('button'); btn.textContent=b[0];
    btn.style.cssText='width:38px;height:30px;border-radius:8px;border:1px solid rgba(212,175,55,.3);background:rgba(212,175,55,.08);color:#F3EEDD;font-size:15px;cursor:pointer;line-height:1';
    btn.onmouseenter=function(){btn.style.background='rgba(212,175,55,.25)'};
    btn.onmouseleave=function(){btn.style.background='rgba(212,175,55,.08)'};
    btn.onclick=function(e){e.stopPropagation(); if(window.__TAURI__){window.__TAURI__.core.invoke(b[1])}};
    bar.appendChild(btn);
  });
  document.body.prepend(bar);
  document.body.style.paddingTop='48px';
})();
"#;

fn wait_for_backend_then_show(app: AppHandle) {
    std::thread::spawn(move || {
        for _ in 0..120 {
            if TcpStream::connect(("127.0.0.1", 8766)).is_ok() {
                if let Some(win) = app.get_webview_window("main") {
                    let _ = win.show();
                    let _ = win.set_focus();
                    // Give the page a moment, then inject the header.
                    std::thread::sleep(Duration::from_millis(600));
                    let _ = win.eval(HEADER_SCRIPT);
                }
                return;
            }
            std::thread::sleep(Duration::from_millis(500));
        }
        if let Some(win) = app.get_webview_window("main") {
            let _ = win.show();
        }
    });
}

#[tauri::command]
fn win_min(app: AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.minimize();
    }
}

#[tauri::command]
fn win_max(app: AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        if win.is_maximized().unwrap_or(false) {
            let _ = win.unmaximize();
        } else {
            let _ = win.maximize();
        }
    }
}

#[tauri::command]
fn win_close(app: AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.close();
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .manage(BackendState(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![win_min, win_max, win_close])
        .setup(|app| {
            if let Some(root) = find_repo_root() {
                let child = spawn_backend(&root);
                *app.state::<BackendState>().0.lock().unwrap() = child;
            } else {
                eprintln!("[vox-shell] repo root (backend/vox/server.py) not found");
            }
            wait_for_backend_then_show(app.handle().clone());
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { .. } = event {
                kill_backend(&*window.app_handle().state::<BackendState>());
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building VOX")
        .run(|app, event| {
            if let RunEvent::ExitRequested { .. } = event {
                kill_backend(&*app.state::<BackendState>());
            }
        });
}
