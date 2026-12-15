// Windows: embeds the app icon (resource id 1, shown by Explorer, the taskbar and the window) and
// the version info from Cargo.toml (Properties → Details).
fn main() {
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        let mut res = winresource::WindowsResource::new();
        res.set_icon("../assets/icon.ico")
            .set("ProductName", "Motion Studio")
            .set("FileDescription", "Motion Studio")
            .set("LegalCopyright", "SimpleMovementDetection contributors");
        res.compile().expect("couldn't embed the icon (needs the Windows SDK's rc.exe)");
    }
    println!("cargo:rerun-if-changed=../assets/icon.ico");
}
