fn main() {
    println!("cargo:rerun-if-changed=../backend");
    tauri_build::build();
}
