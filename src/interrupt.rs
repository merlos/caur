//! Linux signal handlers do nothing except set a lock-free flag. Ordinary Rust
//! code reports recovery once the foreground operation has stopped.
use anyhow::{bail, Result};
use std::sync::atomic::{AtomicBool, Ordering};

static CANCELLED: AtomicBool = AtomicBool::new(false);
const SIGNALS: [i32; 2] = [2, 15]; // SIGINT, SIGTERM on Linux.

extern "C" {
    fn signal(signum: i32, handler: usize) -> usize;
    fn siginterrupt(signum: i32, flag: i32) -> i32;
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
                bail!("could not install initialization cancellation handler");
            }
            guard.previous.push((signum, old));
            // Interrupt terminal reads instead of restarting them indefinitely.
            if unsafe { siginterrupt(signum, 1) } != 0 {
                bail!("could not configure initialization cancellation handler");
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
        bail!("initialization cancelled; no further operations will run");
    }
    Ok(())
}

pub fn cancelled() -> bool {
    CANCELLED.load(Ordering::SeqCst)
}
