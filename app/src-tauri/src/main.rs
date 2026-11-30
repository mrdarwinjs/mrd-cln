// No console window next to the app in release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

//! The window's native side. All the work is done by the Python backend (mrdcln/bridge.py):
//! this file only starts it, forwards one JSON line per request to its stdin and passes every
//! line it prints to the window as a "backend" event.

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;

use tauri::{AppHandle, Emitter, Manager, State};

#[derive(Default)]
struct Backend(Mutex<Option<(Child, ChildStdin)>>);

/// The packaged backend next to the app; in development builds only, the Python sources.
fn backend_command(app: &AppHandle) -> Result<Command, String> {
    let packaged = app
        .path()
        .resource_dir()
        .map_err(|e| e.to_string())?
        .join("backend")
        .join("mrd-cln-backend.exe");
    if packaged.is_file() {
        return Ok(Command::new(packaged));
    }
    if cfg!(debug_assertions) {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..");
        let mut command = Command::new("python");
        command.arg(root.join("bridge_main.py")).current_dir(root);
        return Ok(command);
    }
    Err("The backend is missing. Reinstall mrd cleaner.".into())
}

fn start(app: &AppHandle) -> Result<(Child, ChildStdin), String> {
    let mut command = backend_command(app)?;
    if std::env::args().any(|a| a == "--dry-run") {
        command.arg("--dry-run");
    }
    command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(if cfg!(debug_assertions) { Stdio::inherit() } else { Stdio::null() });
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = command.spawn().map_err(|e| format!("Could not start the backend: {e}"))?;
    let stdin = child.stdin.take().ok_or("no stdin")?;
    let stdout = child.stdout.take().ok_or("no stdout")?;
    let app = app.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines() {
            let Ok(line) = line else { break };
            if let Ok(message) = serde_json::from_str::<serde_json::Value>(&line) {
                let _ = app.emit("backend", message);
            }
        }
        let _ = app.emit("backend-closed", ());
    });
    Ok((child, stdin))
}

/// Sends one request to the backend, (re)starting it when needed.
#[tauri::command]
fn request(app: AppHandle, backend: State<Backend>, message: serde_json::Value) -> Result<(), String> {
    let mut slot = backend.0.lock().map_err(|_| "backend lock")?;
    let alive = matches!(slot.as_mut().map(|(child, _)| child.try_wait()), Some(Ok(None)));
    if !alive {
        *slot = Some(start(&app)?);
    }
    let (_, stdin) = slot.as_mut().ok_or("no backend")?;
    writeln!(stdin, "{message}").and_then(|_| stdin.flush()).map_err(|e| e.to_string())
}

/// Starts the app again with administrator rights (UAC) and closes this one.
#[tauri::command]
fn relaunch_as_admin(app: AppHandle) -> Result<(), String> {
    #[cfg(windows)]
    {
        use std::os::windows::ffi::OsStrExt;
        use windows_sys::Win32::UI::Shell::ShellExecuteW;
        use windows_sys::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;

        let wide = |s: &std::ffi::OsStr| s.encode_wide().chain(Some(0)).collect::<Vec<u16>>();
        let exe = std::env::current_exe().map_err(|e| e.to_string())?;
        let dry = if std::env::args().any(|a| a == "--dry-run") { "--dry-run" } else { "" };
        let (verb, file, args) = (wide("runas".as_ref()), wide(exe.as_os_str()), wide(dry.as_ref()));
        // SAFETY: the three strings are NUL-terminated and outlive the call.
        let result = unsafe {
            ShellExecuteW(std::ptr::null_mut(), verb.as_ptr(), file.as_ptr(), args.as_ptr(), std::ptr::null(), SW_SHOWNORMAL)
        };
        if result as usize <= 32 {
            return Err("Administrator rights were not granted.".into());
        }
        app.exit(0);
    }
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .manage(Backend::default())
        .invoke_handler(tauri::generate_handler![request, relaunch_as_admin])
        .run(tauri::generate_context!())
        .expect("error while running mrd cleaner");
}
