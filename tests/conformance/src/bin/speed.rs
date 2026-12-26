//! Measures how long threads wait for each other through Windows (FSD 005, R10).
//!
//! Prints one line per measurement, in microseconds for one step. Lower is faster.
//! Each is taken five times and the middle one counts, so one disturbance does not show.

use std::ffi::c_void;
use std::thread;
use std::time::Instant;

type Handle = *mut c_void;

#[link(name = "kernel32")]
extern "system" {
    fn CreateEventW(security: *const c_void, manual: i32, set: i32, name: *const u16) -> Handle;
    fn SetEvent(event: Handle) -> i32;
    fn CreateMutexW(security: *const c_void, owned: i32, name: *const u16) -> Handle;
    fn ReleaseMutex(mutex: Handle) -> i32;
    fn WaitForSingleObject(object: Handle, milliseconds: u32) -> u32;
    fn WaitForMultipleObjects(count: u32, objects: *const Handle, all: i32, milliseconds: u32) -> u32;
}

const LIMIT: u32 = 30_000;
const NONE: *const c_void = std::ptr::null();

/// A handle that threads may share. They all end before it is used again.
#[derive(Clone, Copy)]
struct Shared(Handle);
unsafe impl Send for Shared {}

impl Shared {
    fn event() -> Shared {
        Shared(unsafe { CreateEventW(NONE, 0, 0, std::ptr::null()) })
    }
    fn mutex() -> Shared {
        Shared(unsafe { CreateMutexW(NONE, 0, std::ptr::null()) })
    }
    fn set(self) {
        assert_ne!(unsafe { SetEvent(self.0) }, 0);
    }
    fn wait(self) {
        assert_eq!(unsafe { WaitForSingleObject(self.0, LIMIT) }, 0);
    }
    fn release(self) {
        assert_ne!(unsafe { ReleaseMutex(self.0) }, 0);
    }
}

/// Two threads wake each other in turn.
fn turns(steps: u32) {
    let (ping, pong) = (Shared::event(), Shared::event());
    let other = thread::spawn(move || {
        for _ in 0..steps {
            ping.wait();
            pong.set();
        }
    });
    for _ in 0..steps {
        ping.set();
        pong.wait();
    }
    other.join().unwrap();
}

/// Four threads need the same lock.
fn one_lock(steps: u32) {
    let lock = Shared::mutex();
    let threads: Vec<_> = (0..4)
        .map(|_| {
            thread::spawn(move || {
                for _ in 0..steps / 4 {
                    lock.wait();
                    lock.release();
                }
            })
        })
        .collect();
    threads.into_iter().for_each(|thread| thread.join().unwrap());
}

/// One thread waits for whichever of eight events comes first.
fn any_of_eight(steps: u32) {
    let events: Vec<Handle> = (0..8).map(|_| Shared::event().0).collect();
    for step in 0..steps {
        let next = step % 8;
        Shared(events[next as usize]).set();
        assert_eq!(unsafe { WaitForMultipleObjects(8, events.as_ptr(), 0, LIMIT) }, next);
    }
}

fn main() {
    let measurements: [(&str, fn(u32)); 3] =
        [("taking turns", turns), ("four threads and one lock", one_lock), ("any of eight events", any_of_eight)];
    for (name, work) in measurements {
        const STEPS: u32 = 20_000;
        let mut times: Vec<f64> = (0..5)
            .map(|_| {
                let start = Instant::now();
                work(STEPS);
                start.elapsed().as_secs_f64() * 1e6 / STEPS as f64
            })
            .collect();
        times.sort_by(f64::total_cmp);
        println!("{name} = {:.2} microseconds", times[2]);
    }
    println!("# finished");
}
