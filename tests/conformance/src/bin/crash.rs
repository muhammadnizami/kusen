//! Crashes. Used to check that the test system reports a crash (FSD 001, C7).
fn main() {
    println!("crash.started = yes");
    unsafe { std::ptr::null_mut::<u32>().write_volatile(1) };
}
