use std::path::{Path, PathBuf};

// Match threaddesk.storage.paths before starting the packaged backend.
pub fn default_root(home: &Path, macos: bool) -> PathBuf {
    let legacy = home.join(".threaddesk");
    if !macos || legacy.is_symlink() {
        return legacy;
    }
    let current = home.join("Library/Application Support/KiraBridge Family/ThreadDesk");
    if !legacy.exists()
        || ((current.join("threads").is_dir() || current.join("threaddesk.sqlite3").is_file())
            && legacy
                .read_dir()
                .is_ok_and(|mut items| items.next().is_none()))
    {
        return current;
    }
    legacy
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_fresh_mac_uses_family_support() {
        let home = std::env::temp_dir().join(format!("td-home-{}", std::process::id()));
        std::fs::create_dir(&home).unwrap();
        let legacy = home.join(".threaddesk");
        assert_eq!(default_root(&home, false), legacy);
        assert_eq!(
            default_root(&home, true),
            home.join("Library/Application Support/KiraBridge Family/ThreadDesk")
        );
        std::fs::create_dir(&legacy).unwrap();
        assert_eq!(default_root(&home, true), legacy);
        std::fs::remove_dir(&legacy).unwrap();
        std::fs::remove_dir(&home).unwrap();
    }
}
