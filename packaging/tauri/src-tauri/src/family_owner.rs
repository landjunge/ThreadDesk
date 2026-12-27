//! Per-account ownership. Send only a focus request, never arguments or file paths.
use std::fs::{self, OpenOptions};
use std::io::{self, ErrorKind};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{DirBuilderExt, FileTypeExt, MetadataExt, OpenOptionsExt};
use std::os::unix::net::UnixDatagram;
use std::path::Path;
use std::time::Duration;

extern "C" {
    fn flock(fd: i32, operation: i32) -> i32;
    fn geteuid() -> u32;
}

pub struct Owner {
    _lock: fs::File,
    listener: UnixDatagram,
}

pub fn claim(folder: &Path) -> io::Result<Option<Owner>> {
    fs::DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(folder)?;
    let dir = folder.symlink_metadata()?;
    // SAFETY: geteuid has no arguments and returns the effective user ID.
    let uid = unsafe { geteuid() };
    if !dir.is_dir() || dir.uid() != uid || dir.mode() & 0o022 != 0 {
        return Err(ErrorKind::PermissionDenied.into());
    }
    let private = folder.join("instance");
    fs::DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(&private)?;
    let dir = private.symlink_metadata()?;
    if !dir.is_dir() || dir.uid() != uid || dir.mode() & 0o077 != 0 {
        return Err(ErrorKind::PermissionDenied.into());
    }
    let lock_path = private.join("owner");
    if lock_path.is_symlink() {
        return Err(ErrorKind::PermissionDenied.into());
    }
    let lock = OpenOptions::new()
        .create(true)
        .truncate(false)
        .mode(0o600)
        .read(true)
        .write(true)
        .open(lock_path)?;
    let meta = lock.metadata()?;
    if !meta.is_file() || meta.uid() != uid || meta.nlink() != 1 {
        return Err(ErrorKind::PermissionDenied.into());
    }
    let path = private.join("show");
    // SAFETY: lock owns the descriptor. LOCK_EX | LOCK_NB on Darwin and Linux.
    if unsafe { flock(lock.as_raw_fd(), 2 | 4) } != 0 {
        let err = io::Error::last_os_error();
        if err.kind() != ErrorKind::WouldBlock {
            return Err(err);
        }
        let client = UnixDatagram::unbound()?;
        client.set_write_timeout(Some(Duration::from_secs(1)))?;
        for _ in 0..40 {
            match client.send_to(b"show", &path) {
                Ok(_) => return Ok(None),
                Err(e)
                    if matches!(e.kind(), ErrorKind::NotFound | ErrorKind::ConnectionRefused) =>
                {
                    std::thread::sleep(Duration::from_millis(25))
                }
                Err(e) => return Err(e),
            }
        }
        return Err(ErrorKind::TimedOut.into());
    }
    match path.symlink_metadata() {
        Ok(meta) if meta.file_type().is_socket() && meta.uid() == uid => fs::remove_file(&path)?,
        Ok(_) => return Err(ErrorKind::PermissionDenied.into()),
        Err(e) if e.kind() == ErrorKind::NotFound => (),
        Err(e) => return Err(e),
    }
    Ok(Some(Owner {
        _lock: lock,
        listener: UnixDatagram::bind(path)?,
    }))
}

impl Owner {
    pub fn listen(self, focus: impl Fn() + Send + 'static) -> io::Result<()> {
        std::thread::Builder::new()
            .name("family-focus".into())
            .spawn(move || {
                let owner = self;
                let mut msg = [0; 8];
                loop {
                    match owner.listener.recv(&mut msg) {
                        Ok(4) if &msg[..4] == b"show" => focus(),
                        Ok(_) => (),
                        Err(e) if e.kind() == ErrorKind::Interrupted => continue,
                        Err(_) => break,
                    }
                }
            })?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn second_start_signals_owner_and_update_preserves_files() {
        let dir = std::env::temp_dir().join(format!("fo-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        fs::write(dir.join("existing"), b"keep").unwrap();
        let a = claim(&dir).unwrap().unwrap();
        assert!(claim(&dir).unwrap().is_none());
        let mut msg = [0; 4];
        a.listener
            .set_read_timeout(Some(Duration::from_secs(1)))
            .unwrap();
        assert_eq!(a.listener.recv(&mut msg).unwrap(), 4);
        assert_eq!(&msg, b"show");
        drop(a);
        assert!(claim(&dir).unwrap().is_some());
        assert_eq!(fs::read(dir.join("existing")).unwrap(), b"keep");
        fs::remove_dir_all(dir).unwrap();
    }
}
