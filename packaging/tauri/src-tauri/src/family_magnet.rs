//! Native AppKit window ownership for the macOS Family surface.

use std::{
    ffi::{c_char, c_void, CString},
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc,
    },
    time::Duration,
};
use tauri::WebviewWindow;

const PRODUCTS: [&str; 6] = [
    "kirabridge",
    "threaddesk",
    "4allpass",
    "tollgate",
    "agent-authority",
    "kiros",
];

extern "C" {
    fn td_family_magnet_attach(window: *mut c_void);
    fn td_family_magnet_focus(
        window: *mut c_void,
        target: *const c_char,
        context: *mut c_void,
        completion: extern "C" fn(*mut c_void, i32),
    );
}

/// Tauri calls this in setup on the AppKit thread, before showing the window.
pub fn attach(window: &WebviewWindow) -> tauri::Result<()> {
    let native = window.ns_window()?;
    // The pointer belongs to the live Tauri window. Swift attaches the controller
    // to NSWindow, so it remains valid until that window is destroyed.
    unsafe { td_family_magnet_attach(native) }
    Ok(())
}

struct FocusGuard(Arc<AtomicBool>);
impl Drop for FocusGuard {
    fn drop(&mut self) {
        self.0.store(false, Ordering::Release);
    }
}

struct PendingFocus {
    response: mpsc::SyncSender<&'static str>,
    _guard: FocusGuard,
}

fn outcome(result: i32) -> &'static str {
    match result {
        0 => "focused",
        1 => "missing",
        2 => "failed",
        _ => "uncertain",
    }
}

extern "C" fn complete_focus(context: *mut c_void, result: i32) {
    // Swift promises exactly one callback. The boxed result retains the
    // single-flight guard even if the caller runs out of time.
    let pending = unsafe { Box::from_raw(context.cast::<PendingFocus>()) };
    let _ = pending.response.send(outcome(result));
}

pub async fn focus(
    window: WebviewWindow,
    target: &str,
    busy: Arc<AtomicBool>,
) -> Result<String, String> {
    if !PRODUCTS.contains(&target) {
        return Err("Unknown family product".into());
    }
    let target = CString::new(target).map_err(|_| "Invalid family product")?;
    if busy
        .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
        .is_err()
    {
        return Ok("uncertain".into());
    }
    let guard = FocusGuard(busy);
    let (response, receive) = mpsc::sync_channel(1);
    let native_window = window.clone();
    window
        .run_on_main_thread(move || {
            let Ok(native) = native_window.ns_window() else {
                let _ = response.send("failed");
                return;
            };
            let pending = Box::new(PendingFocus {
                response,
                _guard: guard,
            });
            // The owned target string lives through this C call. Swift copies it
            // and retains the context until it reports the result.
            unsafe {
                td_family_magnet_focus(
                    native,
                    target.as_ptr(),
                    Box::into_raw(pending).cast(),
                    complete_focus,
                )
            }
        })
        .map_err(|_| "Family window activation could not be dispatched")?;
    Ok(
        tauri::async_runtime::spawn_blocking(move || receive.recv_timeout(Duration::from_secs(30)))
            .await
            .ok()
            .and_then(Result::ok)
            .unwrap_or("uncertain")
            .into(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_family_targets_and_focused_receipt() {
        assert!(PRODUCTS.contains(&"kiros"));
        for invalid in ["https://host", "KiROS", "../kiros", "kiros;quit"] {
            assert!(!PRODUCTS.contains(&invalid));
        }
        assert_eq!(outcome(0), "focused");
        assert_eq!(outcome(1), "missing");
        assert_eq!(outcome(2), "failed");
        assert_eq!(outcome(3), "uncertain");
        assert_eq!(outcome(4), "uncertain");
    }
}
