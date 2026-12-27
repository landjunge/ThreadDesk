//! Read a transient identity from the installed KiraBridge. Never select a workspace.
use serde::Deserialize;
use std::{
    io::{Read, Write},
    mem::size_of_val,
    os::{
        fd::AsRawFd,
        unix::{
            fs::{FileTypeExt, MetadataExt},
            net::UnixStream,
        },
    },
    path::PathBuf,
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};
use uuid::Uuid;

const BRIDGE: &[u8] = b"/Applications/KiraBridge.app/Contents/MacOS/KiraBridge";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Reply {
    account: String,
    device: String,
    app: String,
}

fn uuid(text: &str) -> Option<Uuid> {
    let value = Uuid::try_parse(text).ok()?;
    (!value.is_nil() && value.hyphenated().to_string().eq_ignore_ascii_case(text)).then_some(value)
}

fn parse(line: &[u8]) -> Option<(Uuid, Uuid)> {
    let reply: Reply = serde_json::from_slice(line).ok()?;
    if reply.app != "threaddesk" {
        return None;
    }
    Some((uuid(&reply.account)?, uuid(&reply.device)?))
}

fn trusted_peer(stream: &UnixStream, uid: libc::uid_t) -> bool {
    let fd = stream.as_raw_fd();
    let (mut user, mut group, mut pid) = (0, 0, 0_i32);
    let mut size = size_of_val(&pid) as libc::socklen_t;
    let mut path = [0_u8; 4096];
    // SAFETY: stream holds fd open. Each output points to storage of the size passed.
    unsafe {
        if libc::getpeereid(fd, &mut user, &mut group) != 0
            || user != uid
            || libc::getsockopt(
                fd,
                libc::SOL_LOCAL,
                libc::LOCAL_PEERPID,
                (&mut pid as *mut libc::pid_t).cast(),
                &mut size,
            ) != 0
            || size as usize != size_of_val(&pid)
            || pid <= 0
            || libc::proc_pidpath(pid, path.as_mut_ptr().cast(), path.len() as u32) <= 0
        {
            return false;
        }
    }
    path.split(|b| *b == 0).next() == Some(BRIDGE)
}

fn exchange(mut stream: UnixStream) -> Option<(Uuid, Uuid)> {
    let deadline = Instant::now() + Duration::from_secs(10);
    stream
        .set_write_timeout(Some(Duration::from_secs(1)))
        .ok()?;
    stream.write_all(b"{\"action\":\"identity\"}\n").ok()?;
    let mut bytes = [0; 512];
    let mut used = 0;
    while used < bytes.len() {
        stream
            .set_read_timeout(Some(deadline.checked_duration_since(Instant::now())?))
            .ok()?;
        let n = stream.read(&mut bytes[used..]).ok()?;
        if n == 0 {
            return None;
        }
        used += n;
        if bytes[..used].contains(&b'\n') {
            return parse(bytes[..used].strip_suffix(b"\n")?);
        }
    }
    None
}

fn identity() -> Option<(Uuid, Uuid)> {
    // SAFETY: geteuid takes no arguments.
    let uid = unsafe { libc::geteuid() };
    let folder = PathBuf::from(format!("/private/tmp/kbfamily-{uid}"));
    let dir = folder.symlink_metadata().ok()?;
    if !dir.is_dir() || dir.uid() != uid || dir.mode() & 0o077 != 0 {
        return None;
    }
    let path = folder.join("account.sock");
    let socket = path.symlink_metadata().ok()?;
    if !socket.file_type().is_socket() || socket.uid() != uid {
        return None;
    }
    let stream = UnixStream::connect(path).ok()?;
    if !trusted_peer(&stream, uid) {
        return None;
    }
    exchange(stream)
}

// Keep no token or disk state. Each focus transition invalidates earlier responses.
#[derive(Default)]
pub struct Account {
    generation: u64,
    binding: Option<(Uuid, Uuid)>,
}

pub fn focus(state: &Arc<Mutex<Account>>, active: bool) {
    let _ = focus_with(state, active, identity);
}

fn focus_with(
    state: &Arc<Mutex<Account>>,
    active: bool,
    lookup: impl FnOnce() -> Option<(Uuid, Uuid)> + Send + 'static,
) -> Option<std::thread::JoinHandle<()>> {
    let mut account = state.lock().ok()?;
    account.generation += 1;
    account.binding = None;
    if !active {
        return None;
    }
    let generation = account.generation;
    let state = Arc::clone(state);
    std::thread::Builder::new()
        .spawn(move || {
            let binding = lookup();
            if let Ok(mut account) = state.lock() {
                if account.generation == generation {
                    account.binding = binding;
                }
            }
        })
        .ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    const VALID: &str = r#"{"account":"38a1d1b3-7aa0-4c48-b27e-035fae368722","device":"7DF56FC7-F528-4FA5-AEA6-5B204786FE8B","app":"threaddesk"}"#;

    #[test]
    fn exact_identity_request_and_fragmented_response() {
        let (client, mut peer) = UnixStream::pair().unwrap();
        let server = std::thread::spawn(move || {
            let mut line = [0; 128];
            let n = peer.read(&mut line).unwrap();
            assert_eq!(&line[..n], b"{\"action\":\"identity\"}\n");
            peer.write_all(VALID.as_bytes()).unwrap();
            peer.write_all(b"\n").unwrap();
        });
        let (account, device) = exchange(client).unwrap();
        assert_eq!(account.to_string(), "38a1d1b3-7aa0-4c48-b27e-035fae368722");
        assert_eq!(device.to_string(), "7df56fc7-f528-4fa5-aea6-5b204786fe8b");
        server.join().unwrap();
    }

    #[test]
    fn wrong_executable_rejected_even_for_current_user() {
        let (client, _peer) = UnixStream::pair().unwrap();
        assert!(!trusted_peer(&client, unsafe { libc::geteuid() }));
    }

    #[test]
    fn invalid_identity_never_binds() {
        for line in [
            VALID.replace("threaddesk", "kiros"),
            VALID.replace("38a1d1b3", "bad"),
            VALID.replace(
                "7DF56FC7-F528-4FA5-AEA6-5B204786FE8B",
                "00000000-0000-0000-0000-000000000000",
            ),
            VALID.replace('{', r#"{"error":"denied","#),
            VALID.replace('{', r#"{"app":"threaddesk","#),
            r#"{"error":"offline"}"#.into(),
        ] {
            assert!(parse(line.as_bytes()).is_none());
        }
    }

    #[test]
    fn truncated_and_oversized_replies_rejected() {
        for line in [VALID.to_owned(), format!("{}{}\n", VALID, " ".repeat(512))] {
            let (client, mut peer) = UnixStream::pair().unwrap();
            peer.write_all(line.as_bytes()).unwrap();
            peer.shutdown(std::net::Shutdown::Write).unwrap();
            assert!(exchange(client).is_none());
        }
    }

    #[test]
    fn focus_refreshes_and_failure_clears_identity() {
        let state = Arc::new(Mutex::new(Account::default()));
        focus_with(&state, true, || parse(VALID.as_bytes()))
            .unwrap()
            .join()
            .unwrap();
        assert_eq!(state.lock().unwrap().binding, parse(VALID.as_bytes()));
        focus_with(&state, true, || None).unwrap().join().unwrap();
        assert!(state.lock().unwrap().binding.is_none());
    }

    #[test]
    fn losing_focus_discards_in_flight_identity() {
        let state = Arc::new(Mutex::new(Account::default()));
        let (send, receive) = std::sync::mpsc::channel();
        let pending = focus_with(&state, true, move || receive.recv().unwrap()).unwrap();
        focus(&state, false);
        send.send(parse(VALID.as_bytes())).unwrap();
        pending.join().unwrap();
        assert!(state.lock().unwrap().binding.is_none());
    }
}
