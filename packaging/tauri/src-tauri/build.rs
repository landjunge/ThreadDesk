fn main() {
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("macos") {
        build_family_magnet();
    }
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(&["family_switch"])),
    )
    .expect("failed to build ThreadDesk permissions")
}

fn build_family_magnet() {
    use std::{env, path::PathBuf, process::Command};

    // The shared engine is byte-identical to integrations/desktop/FamilyWindowMagnet.swift
    // in landjunge/KiraBridge aa36f3de. The second file adapts it to the Tauri NSWindow.
    const SOURCES: [&str; 2] = [
        "src/macos/FamilyWindowMagnet.swift",
        "src/macos/ThreadDeskMagnetHost.swift",
    ];
    for source in SOURCES {
        println!("cargo:rerun-if-changed={source}");
    }
    println!("cargo:rerun-if-env-changed=DEVELOPER_DIR");
    println!("cargo:rerun-if-env-changed=MACOSX_DEPLOYMENT_TARGET");

    let out = PathBuf::from(env::var_os("OUT_DIR").expect("Cargo build directory missing"));
    let arch = match env::var("CARGO_CFG_TARGET_ARCH").as_deref() {
        Ok("aarch64") => "arm64",
        Ok("x86_64") => "x86_64",
        _ => panic!("Unsupported macOS architecture for Family Magnet"),
    };
    let minimum = env::var("MACOSX_DEPLOYMENT_TARGET").unwrap_or_else(|_| "11.0".into());
    let target = format!("{arch}-apple-macosx{minimum}");
    let archive = out.join("libtd_family_magnet.a");
    let status = Command::new("xcrun")
        .args([
            "swiftc",
            "-swift-version",
            "5",
            "-target",
            &target,
            "-emit-library",
            "-static",
            "-parse-as-library",
            "-module-name",
            "ThreadDeskFamilyMagnet",
        ])
        .args(SOURCES)
        .arg("-o")
        .arg(&archive)
        .status()
        .expect("Swift compiler required for native macOS Family Magnet");
    assert!(
        status.success(),
        "Failed to build the Family Magnet archive"
    );

    let swiftc = Command::new("xcrun")
        .args(["--find", "swiftc"])
        .output()
        .expect("Could not locate Swift compiler");
    assert!(swiftc.status.success(), "Could not locate Swift compiler");
    let swiftc = String::from_utf8(swiftc.stdout).expect("Invalid Swift compiler location");
    let runtime = PathBuf::from(swiftc.trim())
        .parent()
        .expect("Swift compiler directory missing")
        .join("../lib/swift/macosx");
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-search=native={}", runtime.display());
    println!("cargo:rustc-link-search=native=/usr/lib/swift");
    println!("cargo:rustc-link-lib=static=td_family_magnet");
    println!("cargo:rustc-link-lib=framework=AppKit");
    println!("cargo:rustc-link-arg=-Wl,-rpath,/usr/lib/swift");
}
