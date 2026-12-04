use std::io::{self, IsTerminal, Write};

fn paint(text: &str, color: &str, terminal: bool) -> String {
    if terminal
        && std::env::var_os("NO_COLOR").is_none()
        && std::env::var("TERM").as_deref() != Ok("dumb")
    {
        format!("\x1b[{color}m{text}\x1b[0m")
    } else {
        text.to_owned()
    }
}

pub fn action(message: &str) {
    println!("{}", paint(message, "36", io::stdout().is_terminal()));
    let _ = io::stdout().flush();
}

pub fn highlight(message: &str) -> String {
    paint(message, "1;36", io::stdout().is_terminal())
}

pub fn success(message: &str) {
    println!("{}", paint(message, "32", io::stdout().is_terminal()));
}

pub fn warning(message: &str) {
    eprintln!("{}", paint(message, "33", io::stderr().is_terminal()));
}

pub fn failure(message: &str) {
    eprintln!("{}", paint(message, "31", io::stderr().is_terminal()));
}

pub fn prompt(message: &str) {
    print!("{}", paint(message, "33", io::stdout().is_terminal()));
    let _ = io::stdout().flush();
}

pub struct Progress {
    pub step: usize,
}

impl Progress {
    pub fn new() -> Self {
        Self { step: 0 }
    }

    pub fn start(&mut self, message: &str) -> anyhow::Result<()> {
        crate::interrupt::check()?;
        self.step += 1;
        action(&format!("[{}/10] {message}", self.step));
        Ok(())
    }

    pub fn done(&self) -> anyhow::Result<()> {
        crate::interrupt::check()?;
        success(&format!("[{}/10] OK", self.step));
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn redirected_output_has_no_ansi_codes() {
        assert_eq!(
            super::paint("[1/10] Checking", "36", false),
            "[1/10] Checking"
        );
        assert_eq!(
            super::paint("caur package add github-user/project-repo", "1;36", false),
            "caur package add github-user/project-repo"
        );
    }
}
