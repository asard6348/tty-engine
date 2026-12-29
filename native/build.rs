fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-env-changed=PYO3_CROSS_LIB_DIR");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("android") {
        println!("cargo:rustc-link-arg=-Wl,-z,max-page-size=16384");
        if let Ok(dir) = std::env::var("PYO3_CROSS_LIB_DIR") {
            println!("cargo:rustc-link-search=native={}", dir);
        }
    }
}
