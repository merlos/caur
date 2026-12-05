//! Linux signal handlers do nothing except set a lock-free flag. Ordinary Rust
//! code reports recovery once the foreground operation has stopped.
use anyhow::{bail, Result};
use std::sync::atomic::{AtomicBool, Ordering};

static CANCELLED: AtomicBool = AtomicBool::new(false);
const SIGNALS: [i32; 2] = [2, 15]; // SIGINT, SIGTERM on Linux.

extern "C" {
    fn signal(signum: i32, handler: usize) -> usize;
    fn siginterrupt(signum: i32, flag: i32) -> i32;
    fn kill(pid: i32, signal: i32) -> i32;
}

extern "C" fn cancel(_: i32) {
    CANCELLED.store(true, Ordering::SeqCst);
}

pub struct Guard {
    previous: Vec<(i32, usize)>,
}

impl Guard {
    pub fn install() -> Result<Self> {
        CANCELLED.store(false, Ordering::SeqCst);
        let mut guard = Self { previous: vec![] };
        for signum in SIGNALS {
            // SAFETY: the handler only writes an AtomicBool and remains valid
            // for the process lifetime. SIG_ERR is (void (*)(int))-1.
            let old = unsafe { signal(signum, cancel as *const () as usize) };
            if old == usize::MAX {
                bail!("could not install cancellation handler");
            }
            guard.previous.push((signum, old));
            // Interrupt terminal reads instead of restarting them indefinitely.
            if unsafe { siginterrupt(signum, 1) } != 0 {
                bail!("could not configure cancellation handler");
            }
        }
        Ok(guard)
    }
}

impl Drop for Guard {
    fn drop(&mut self) {
        for &(signum, previous) in &self.previous {
            // SAFETY: restore exactly the previously returned signal handler.
            unsafe {
                signal(signum, previous);
            }
        }
    }
}

pub fn check() -> Result<()> {
    if CANCELLED.load(Ordering::SeqCst) {
        bail!("operation cancelled; no further operations will run");
    }
    Ok(())
}

pub fn cancelled() -> bool {
    CANCELLED.load(Ordering::SeqCst)
}

/// Give Python a chance to unwind its container context managers before falling
/// back to a hard kill. Signal only our own child, never unrelated processes.
pub fn stop(child: &mut std::process::Child) -> std::io::Result<()> {
    use std::{
        thread,
        time::{Duration, Instant},
    };
    // SAFETY: child.id() identifies the subprocess we own; SIGINT requests its
    // normal interrupt cleanup (Python's KeyboardInterrupt).
    unsafe { kill(child.id() as i32, 2) };
    let deadline = Instant::now() + Duration::from_secs(5);
    while Instant::now() < deadline {
        if child.try_wait()?.is_some() {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(20));
    }
    child.kill()?;
    child.wait()?;
    Ok(())
}
