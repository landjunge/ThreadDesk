//! Magnet mode: one shared outer window frame for the family apps.
//!
//! Protocol (KiraBridge `docs/UI-SCHEMA.md`, "Native window geometry and Magnet mode"):
//! `<family home>/Window Magnet/state.json` holds `{version:1, revision, enabled, frame?}` with the
//! frame in AppKit desktop points (origin lower left). A flock on `state.lock` serializes writers,
//! an atomic replace gives readers a whole snapshot. Work plan 7bb627e45ec3, design d08b73529010.
use serde_json::{json, Value};
use std::{
    fs::{self, File, OpenOptions},
    io::{self, Write},
    os::unix::{fs::OpenOptionsExt, io::AsRawFd},
    path::{Path, PathBuf},
};

/// Smallest outer window the shared frame may impose (UI-SCHEMA).
pub const MIN_OUTER: (f64, f64) = (820.0, 640.0);

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Frame {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

impl Frame {
    pub fn is_valid(&self) -> bool {
        [self.x, self.y, self.width, self.height]
            .iter()
            .all(|v| v.is_finite())
            && self.width > 0.0
            && self.height > 0.0
    }
    fn json(&self) -> Value {
        json!({"x": self.x, "y": self.y, "width": self.width, "height": self.height})
    }
    fn parse(value: &Value) -> Option<Frame> {
        let frame = Frame {
            x: value.get("x")?.as_f64()?,
            y: value.get("y")?.as_f64()?,
            width: value.get("width")?.as_f64()?,
            height: value.get("height")?.as_f64()?,
        };
        frame.is_valid().then_some(frame)
    }
    /// Window position/size (top-left origin, points) to the shared AppKit frame.
    pub fn from_top_left(
        left: f64,
        top: f64,
        width: f64,
        height: f64,
        primary_height: f64,
    ) -> Frame {
        Frame {
            x: left,
            y: primary_height - top - height,
            width,
            height,
        }
    }
    /// The shared frame as (left, top, width, height), top-left origin, points.
    pub fn to_top_left(&self, primary_height: f64) -> (f64, f64, f64, f64) {
        (
            self.x,
            primary_height - self.y - self.height,
            self.width,
            self.height,
        )
    }
    /// A neighbour with a smaller minimum must not be squeezed below its own limit.
    pub fn at_least_minimum(&self) -> Frame {
        Frame {
            width: self.width.max(MIN_OUTER.0),
            height: self.height.max(MIN_OUTER.1),
            ..*self
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct State {
    pub revision: u64,
    pub enabled: bool,
    pub frame: Option<Frame>,
}

impl Default for State {
    fn default() -> Self {
        State {
            revision: 0,
            enabled: true,
            frame: None,
        }
    }
}

impl State {
    fn to_json(&self) -> Value {
        let mut value = json!({"version": 1, "revision": self.revision, "enabled": self.enabled});
        if let Some(frame) = self.frame {
            value["frame"] = frame.json();
        }
        value
    }
    pub fn parse(bytes: &[u8]) -> Option<State> {
        let value: Value = serde_json::from_slice(bytes).ok()?;
        if value.get("version")?.as_i64()? != 1 {
            return None;
        }
        let frame = match value.get("frame") {
            None | Some(Value::Null) => None,
            Some(raw) => Some(Frame::parse(raw)?),
        };
        Some(State {
            revision: value.get("revision")?.as_u64()?,
            enabled: value.get("enabled")?.as_bool()?,
            frame,
        })
    }
}

pub struct Store {
    dir: PathBuf,
}

impl Store {
    pub fn new(dir: PathBuf) -> Store {
        Store { dir }
    }

    /// `<KIRABRIDGE_FAMILY_HOME or ~/Library/Application Support/KiraBridge Family>/Window Magnet`.
    pub fn standard(home: &Path) -> Store {
        let base = std::env::var_os("KIRABRIDGE_FAMILY_HOME")
            .filter(|value| !value.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join("Library/Application Support/KiraBridge Family"));
        Store::new(base.join("Window Magnet"))
    }

    pub fn dir(&self) -> &Path {
        &self.dir
    }

    /// A missing file is the default state; a corrupt or foreign-version file is an error.
    pub fn read(&self) -> io::Result<State> {
        match fs::read(self.dir.join("state.json")) {
            Ok(bytes) => State::parse(&bytes)
                .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "magnet state invalid")),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(State::default()),
            Err(error) => Err(error),
        }
    }

    pub fn join(&self, frame: Frame, has_peers: bool) -> io::Result<State> {
        self.update(|state| {
            if state.enabled && (!has_peers || state.frame.is_none()) {
                state.frame = Some(frame);
            }
        })
    }

    pub fn publish(&self, frame: Frame) -> io::Result<State> {
        self.update(|state| {
            if state.enabled {
                state.frame = Some(frame);
            }
        })
    }

    pub fn toggle(&self, frame: Frame) -> io::Result<State> {
        self.update(|state| {
            state.enabled = !state.enabled;
            state.frame = state.enabled.then_some(frame);
        })
    }

    fn update(&self, transform: impl FnOnce(&mut State)) -> io::Result<State> {
        fs::create_dir_all(&self.dir)?;
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&self.dir, fs::Permissions::from_mode(0o700))?;
        }
        let lock = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .mode(0o600)
            .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
            .open(self.dir.join("state.lock"))?;
        flock_exclusive(&lock)?;
        let previous = self.read()?;
        let mut state = previous.clone();
        transform(&mut state);
        if state.frame.is_some_and(|frame| !frame.is_valid()) {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "invalid frame"));
        }
        if state == previous {
            return Ok(state);
        }
        state.revision = state.revision.wrapping_add(1);
        let temporary = self.dir.join(format!(".state-{}.tmp", std::process::id()));
        let mut file = OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .mode(0o600)
            .custom_flags(libc::O_NOFOLLOW)
            .open(&temporary)?;
        file.write_all(&serde_json::to_vec(&state.to_json())?)?;
        file.sync_all()?;
        fs::rename(&temporary, self.dir.join("state.json"))?;
        Ok(state)
    }
}

fn flock_exclusive(file: &File) -> io::Result<()> {
    loop {
        if unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX) } == 0 {
            return Ok(());
        }
        let error = io::Error::last_os_error();
        if error.kind() != io::ErrorKind::Interrupted {
            return Err(error);
        }
    }
}

/// Tauri wiring: publish this window's moves, follow the shared frame, expose state and toggle.
pub mod host {
    use super::{Frame, State, Store};
    use std::{
        sync::{
            atomic::{AtomicBool, AtomicU64, Ordering},
            Arc, Mutex,
        },
        thread,
        time::{Duration, Instant},
    };
    use tauri::{Emitter, LogicalPosition, LogicalSize, Manager, WebviewWindow};

    const TICK: Duration = Duration::from_millis(50);
    const SETTLE: Duration = Duration::from_millis(33);
    const READ_EVERY: u32 = 5; // every 250 ms

    pub struct Magnet {
        store: Store,
        state: Mutex<State>,
        applying: AtomicBool,
        /// Milliseconds since `started` of the last own move/resize that still has to be published.
        dirty_at: AtomicU64,
        started: Instant,
        /// This app's product name, so that it never counts itself as a peer.
        own: &'static str,
    }

    /// Other family apps that are currently running (a stale stored frame is ignored without them).
    pub fn has_peers(own: &str) -> bool {
        let Ok(out) = std::process::Command::new("/bin/ps")
            .args(["-axo", "comm="])
            .output()
        else {
            return false;
        };
        let text = String::from_utf8_lossy(&out.stdout);
        [
            "KiraBridge",
            "ThreadDesk",
            "4AllPass",
            "TollGate",
            "Agent Authority",
            "KirOS",
        ]
        .iter()
        .filter(|name| **name != own)
        .any(|name| text.contains(&format!("/{name}.app/")))
    }

    fn primary_height(window: &WebviewWindow) -> Option<f64> {
        let monitor = window.primary_monitor().ok()??;
        Some(monitor.size().height as f64 / monitor.scale_factor())
    }

    /// The window's outer frame in AppKit desktop points.
    pub fn frame_of(window: &WebviewWindow) -> Option<Frame> {
        let scale = window.scale_factor().ok()?;
        let position = window.outer_position().ok()?.to_logical::<f64>(scale);
        let size = window.outer_size().ok()?.to_logical::<f64>(scale);
        Some(Frame::from_top_left(
            position.x,
            position.y,
            size.width,
            size.height,
            primary_height(window)?,
        ))
    }

    fn usable(window: &WebviewWindow) -> bool {
        window.is_visible().unwrap_or(false)
            && !window.is_minimized().unwrap_or(true)
            && !window.is_fullscreen().unwrap_or(true)
    }

    impl Magnet {
        pub fn new(store: Store, own: &'static str) -> Arc<Magnet> {
            Arc::new(Magnet {
                store,
                state: Mutex::new(State::default()),
                applying: AtomicBool::new(false),
                dirty_at: AtomicU64::new(0),
                started: Instant::now(),
                own,
            })
        }

        pub fn snapshot(&self) -> State {
            self.state
                .lock()
                .map(|state| state.clone())
                .unwrap_or_default()
        }

        fn set(&self, state: State) {
            if let Ok(mut current) = self.state.lock() {
                *current = state;
            }
        }

        pub fn toggle(&self, window: &WebviewWindow) -> Result<State, String> {
            let frame = frame_of(window).ok_or("window frame unavailable")?;
            let state = self
                .store
                .toggle(frame)
                .map_err(|error| error.to_string())?;
            self.set(state.clone());
            self.apply(window);
            let _ = window.emit("magnet-state", state.enabled);
            Ok(state)
        }

        /// Called from the window-event handler: remember that our own frame changed.
        pub fn moved(&self) {
            if !self.applying.load(Ordering::Acquire) {
                let now = self.started.elapsed().as_millis() as u64 + 1;
                self.dirty_at.store(now, Ordering::Release);
            }
        }

        fn apply(&self, window: &WebviewWindow) {
            let state = self.snapshot();
            let (true, Some(shared)) = (state.enabled, state.frame) else {
                return;
            };
            if !usable(window) || frame_of(window) == Some(shared) {
                return;
            }
            let Some(height) = primary_height(window) else {
                return;
            };
            let (left, top, width, height_pts) = shared.at_least_minimum().to_top_left(height);
            // A stored frame may refer to a monitor that is gone.
            let on_screen = window
                .available_monitors()
                .map(|monitors| {
                    monitors.iter().any(|monitor| {
                        let scale = monitor.scale_factor();
                        let origin = monitor.position().to_logical::<f64>(scale);
                        let size = monitor.size().to_logical::<f64>(scale);
                        left < origin.x + size.width
                            && left + width > origin.x
                            && top < origin.y + size.height
                            && top + height_pts > origin.y
                    })
                })
                .unwrap_or(true);
            if !on_screen {
                return;
            }
            self.applying.store(true, Ordering::Release);
            let _ = window.set_size(LogicalSize::new(width, height_pts));
            let _ = window.set_position(LogicalPosition::new(left, top));
            self.applying.store(false, Ordering::Release);
        }

        fn publish_if_settled(&self, window: &WebviewWindow) {
            let at = self.dirty_at.load(Ordering::Acquire);
            if at == 0
                || self.started.elapsed().as_millis() as u64 + 1 < at + SETTLE.as_millis() as u64
            {
                return;
            }
            self.dirty_at.store(0, Ordering::Release);
            if !(self.snapshot().enabled && window.is_focused().unwrap_or(false) && usable(window))
            {
                return;
            }
            if let Some(frame) = frame_of(window) {
                if let Ok(state) = self.store.publish(frame) {
                    self.set(state);
                }
            }
        }

        /// Join the shared frame, then keep following it and publishing moves until the app ends.
        pub fn start(self: &Arc<Self>, window: WebviewWindow) {
            if let Some(frame) = frame_of(&window) {
                if let Ok(state) = self.store.join(frame, has_peers(self.own)) {
                    self.set(state);
                }
            }
            self.apply(&window);
            let magnet = Arc::clone(self);
            thread::spawn(move || {
                let mut tick = 0u32;
                loop {
                    thread::sleep(TICK);
                    tick = tick.wrapping_add(1);
                    magnet.publish_if_settled(&window);
                    if tick % READ_EVERY == 0 {
                        if let Ok(next) = magnet.store.read() {
                            if next != magnet.snapshot() {
                                let toggled = next.enabled != magnet.snapshot().enabled;
                                magnet.set(next.clone());
                                if toggled {
                                    let _ = window.emit("magnet-state", next.enabled);
                                }
                                magnet.apply(&window);
                            }
                        }
                    }
                }
            });
        }
    }

    pub fn manage(app: &tauri::AppHandle, store: Store, own: &'static str) -> Arc<Magnet> {
        let magnet = Magnet::new(store, own);
        app.manage(Arc::clone(&magnet));
        magnet
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn store(name: &str) -> Store {
        let dir = std::env::temp_dir().join(format!("td-magnet-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        Store::new(dir.join("Window Magnet"))
    }
    fn frame(x: f64) -> Frame {
        Frame {
            x,
            y: 40.0,
            width: 1360.0,
            height: 780.0,
        }
    }

    #[test]
    fn missing_file_is_default_enabled_without_frame() {
        let state = store("missing").read().unwrap();
        assert_eq!(state, State::default());
        assert!(state.enabled && state.frame.is_none() && state.revision == 0);
    }

    #[test]
    fn first_app_publishes_and_a_later_app_adopts_the_shared_frame() {
        let store = store("join");
        let first = store.join(frame(10.0), false).unwrap();
        assert_eq!((first.revision, first.frame), (1, Some(frame(10.0))));
        let second = store.join(frame(900.0), true).unwrap();
        assert_eq!(
            second.frame,
            Some(frame(10.0)),
            "an existing frame is kept when peers run"
        );
        assert_eq!(second.revision, 1, "no change, no new revision");
    }

    #[test]
    fn publish_follows_the_move_and_toggle_clears_then_restores() {
        let store = store("toggle");
        store.join(frame(10.0), false).unwrap();
        assert_eq!(store.publish(frame(50.0)).unwrap().frame, Some(frame(50.0)));
        let off = store.toggle(frame(50.0)).unwrap();
        assert!(!off.enabled && off.frame.is_none());
        assert!(
            store.publish(frame(70.0)).unwrap().frame.is_none(),
            "disabled: nothing published"
        );
        let on = store.toggle(frame(70.0)).unwrap();
        assert!(on.enabled && on.frame == Some(frame(70.0)));
    }

    #[test]
    fn file_matches_the_protocol_and_is_private() {
        use std::os::unix::fs::PermissionsExt;
        let store = store("file");
        store.join(frame(10.0), false).unwrap();
        let raw: Value =
            serde_json::from_slice(&fs::read(store.dir().join("state.json")).unwrap()).unwrap();
        assert_eq!(raw["version"], 1);
        assert_eq!(raw["frame"]["width"], 1360.0);
        assert_eq!(
            fs::metadata(store.dir()).unwrap().permissions().mode() & 0o777,
            0o700
        );
        assert_eq!(
            fs::metadata(store.dir().join("state.lock"))
                .unwrap()
                .permissions()
                .mode()
                & 0o777,
            0o600
        );
    }

    #[test]
    fn foreign_version_or_bad_frame_is_refused_not_overwritten() {
        let store = store("bad");
        fs::create_dir_all(store.dir()).unwrap();
        for text in [
            r#"{"version":2,"revision":1,"enabled":true}"#,
            r#"{"version":1,"revision":1,"enabled":true,"frame":{"x":0,"y":0,"width":0,"height":5}}"#,
            "not json",
        ] {
            fs::write(store.dir().join("state.json"), text).unwrap();
            assert!(store.read().is_err());
            assert!(store.publish(frame(1.0)).is_err());
            assert_eq!(
                fs::read_to_string(store.dir().join("state.json")).unwrap(),
                text
            );
        }
    }

    #[test]
    fn swift_encoded_state_is_readable() {
        let swift = br#"{"version":1,"revision":7,"enabled":true,"frame":{"x":-500,"y":24,"width":1358,"height":664}}"#;
        let state = State::parse(swift).unwrap();
        assert_eq!(state.revision, 7);
        assert_eq!(state.frame.unwrap().x, -500.0);
    }

    #[test]
    fn appkit_and_top_left_coordinates_round_trip() {
        let shared = Frame::from_top_left(100.0, 50.0, 1360.0, 780.0, 1080.0);
        assert_eq!(shared.y, 250.0, "lower-left origin: 1080 - 50 - 780");
        assert_eq!(shared.to_top_left(1080.0), (100.0, 50.0, 1360.0, 780.0));
    }

    #[test]
    fn a_small_neighbour_frame_is_raised_to_the_minimum() {
        let small = Frame {
            x: 0.0,
            y: 0.0,
            width: 500.0,
            height: 400.0,
        };
        let raised = small.at_least_minimum();
        assert_eq!((raised.width, raised.height), (MIN_OUTER.0, MIN_OUTER.1));
    }

    #[test]
    fn concurrent_writers_never_lose_or_tear_the_file() {
        let dir = store("race").dir().to_path_buf();
        let handles: Vec<_> = (0..8)
            .map(|index| {
                let dir = dir.clone();
                std::thread::spawn(move || {
                    for step in 0..20 {
                        Store::new(dir.clone())
                            .publish(frame((index * 100 + step) as f64))
                            .unwrap();
                    }
                })
            })
            .collect();
        for handle in handles {
            handle.join().unwrap();
        }
        let state = Store::new(dir).read().unwrap();
        assert_eq!(
            state.revision, 160,
            "every distinct publish counted exactly once"
        );
    }
}
