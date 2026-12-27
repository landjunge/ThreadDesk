use std::path::{Path, PathBuf};

// Match threaddesk.storage.paths before starting the packaged backend.
pub fn default_root(home: &Path, macos: bool) -> PathBuf {
    let legacy = home.join(".threaddesk");
    if legacy.is_symlink() {
        return legacy;
    }
    let parent = if macos {
        home.join("Library/Application Support")
    } else if cfg!(windows) {
        std::env::var_os("LOCALAPPDATA")
            .filter(|p| !p.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join("AppData/Local"))
    } else {
        std::env::var_os("XDG_DATA_HOME")
            .filter(|p| !p.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join(".local/share"))
    };
    let current = parent.join("KiraBridge Family/ThreadDesk");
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
    fn fresh_profiles_use_family_storage() {
        let home = std::env::temp_dir().join(format!("td-home-{}", std::process::id()));
        std::fs::create_dir(&home).unwrap();
        let legacy = home.join(".threaddesk");
        assert!(default_root(&home, false).ends_with("KiraBridge Family/ThreadDesk"));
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
