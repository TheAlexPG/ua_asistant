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

/// Custom header injected BEFORE the page loads via
/// WebviewWindowBuilder::initialization_script (the old win.eval ran
/// on the placeholder page, where the hostname guard rejected it).
/// Draggable JARVIS-style bar: cyan hairline, monospace telemetry,
/// min/max/close wired to Rust commands.
const HEADER_SCRIPT: &str = r#"
(function injectVoxHeader(){
  function run(){
    if(location.hostname!=='127.0.0.1' && location.hostname!=='localhost') return;
    if(!document.body){ setTimeout(run, 200); return; }
    if(document.getElementById('vox-titlebar')) return;
    var bar=document.createElement('div'); bar.id='vox-titlebar';
    bar.setAttribute('data-tauri-drag-region','');
    bar.style.cssText='position:fixed;top:0;left:0;right:0;height:48px;z-index:9999;display:flex;align-items:center;gap:14px;padding:0 12px 0 16px;background:linear-gradient(90deg,#030507,#07131c 55%,#030507);border-bottom:1px solid rgba(34,211,238,.55);box-shadow:0 0 18px rgba(34,211,238,.18);user-select:none;font-family:Consolas,"JetBrains Mono",monospace';
    bar.innerHTML='<span style="font-weight:700;letter-spacing:.34em;color:#67e8f9;text-shadow:0 0 12px rgba(34,211,238,.8)">VOX</span><span style="font-size:11px;letter-spacing:.18em;color:#7dd3fc;text-transform:uppercase">LOCAL ASSISTANT // HUD</span><span style="flex:1"></span>';
    [['\u2014','win_min'],['\u25A1','win_max'],['\u00D7','win_close']].forEach(function(b){
      var btn=document.createElement('button'); btn.textContent=b[0];
      btn.style.cssText='width:42px;height:32px;border-radius:6px;border:1px solid rgba(34,211,238,.35);background:rgba(34,211,238,.07);color:#e0f2fe;font-size:15px;cursor:pointer;line-height:1';
      btn.onmouseenter=function(){btn.style.background='rgba(34,211,238,.22)'};
      btn.onmouseleave=function(){btn.style.background='rgba(34,211,238,.07)'};
      btn.onclick=function(e){e.stopPropagation(); if(window.__TAURI__){window.__TAURI__.core.invoke(b[1])}};
      bar.appendChild(btn);
    });
    document.body.prepend(bar);
    document.body.style.paddingTop='48px';
  }
  if(document.readyState==='loading'){ document.addEventListener('DOMContentLoaded', run); } else { run(); }
})();
"#;

fn wait_for_backend_then_show(app: AppHandle) {
    std::thread::spawn(move || {
        for _ in 0..120 {
            if TcpStream::connect(("127.0.0.1", 8766)).is_ok() {
                if let Some(win) = app.get_webview_window("main") {
                    let _ = win.show();
                    let _ = win.set_focus();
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
            // Window is built here (not in tauri.conf.json) so the custom
            // header can run as an initialization_script before load.
            let url = "http://127.0.0.1:8766/"
                .parse::<tauri::Url>()
                .expect("static url parses");
            match tauri::WebviewWindowBuilder::new(
                app,
                "main",
                tauri::WebviewUrl::External(url),
            )
            .title("VOX")
            .decorations(false)
            .visible(false)
            .inner_size(1280.0, 860.0)
            .min_inner_size(920.0, 600.0)
            .initialization_script(HEADER_SCRIPT)
            .build()
            {
                Ok(_) => {}
                Err(e) => eprintln!("[vox-shell] window build failed: {e}"),
            }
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
