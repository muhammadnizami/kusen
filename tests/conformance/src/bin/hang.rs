//! Never ends. Used to check that the test system reports a hang (FSD 001, C7).
fn main() {
    println!("hang.started = yes");
    loop {
        std::thread::sleep(std::time::Duration::from_secs(1));
    }
}
