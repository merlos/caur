use std::io::{self, IsTerminal, Write};
use std::{
    collections::VecDeque,
    sync::{Mutex, OnceLock},
};

static PANEL: Mutex<Option<Panel>> = Mutex::new(None);

struct Panel {
    lines: VecDeque<String>,
    drawn: usize,
    live: bool,
    verbose: bool,
    waiting: bool,
}

/// Scope the shared subprocess display and output mode to a CLI command.
pub struct PanelGuard;

impl PanelGuard {
    pub fn start(verbose: bool) -> Self {
        *PANEL.lock().unwrap() = Some(Panel {
            lines: VecDeque::new(),
            drawn: 0,
            live: io::stdout().is_terminal()
                && io::stderr().is_terminal()
                && std::env::var("TERM").as_deref() != Ok("dumb")
                && std::env::var_os("CI").is_none(),
            verbose,
            waiting: false,
        });
        Self
    }
}

impl Drop for PanelGuard {
    fn drop(&mut self) {
        suspend();
        *PANEL.lock().unwrap() = None;
    }
}

pub fn verbose() -> bool {
    PANEL.lock().unwrap().as_ref().is_some_and(|p| p.verbose)
}

// Linux TIOCGWINSZ, matching this CLI's supported platform. No new dependency.
#[repr(C)]
#[derive(Default)]
struct WindowSize {
    rows: u16,
    columns: u16,
    xpixel: u16,
    ypixel: u16,
}

extern "C" {
    fn ioctl(fd: i32, request: usize, ...) -> i32;
}

fn dimensions() -> (usize, usize) {
    let mut size = WindowSize::default();
    // SAFETY: TIOCGWINSZ writes a Linux winsize into the supplied valid pointer.
    let ok = unsafe { ioctl(2, 0x5413, &mut size) } == 0;
    if ok && size.rows > 2 && size.columns > 2 {
        (
            usize::from(size.rows - 2).min(5),
            usize::from(size.columns - 1),
        )
    } else {
        (5, 79)
    }
}

pub fn sanitize(message: &str) -> String {
    let mut text = message.to_owned();
    for (name, value) in std::env::vars() {
        let name = name.to_ascii_uppercase();
        if !value.is_empty()
            && ["TOKEN", "PASSWORD", "PASSPHRASE", "SECRET", "PRIVATE_KEY"]
                .iter()
                .any(|part| name.contains(part))
        {
            text = text.replace(&value, "[REDACTED]");
        }
    }
    // Also protect recognizable credentials not supplied through the environment.
    static PATTERNS: OnceLock<Vec<regex::Regex>> = OnceLock::new();
    for pattern in PATTERNS.get_or_init(|| {
        [
            r"(?:gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+)",
            r#"(?i)(?:authorization|password|passphrase|token|secret)["']?\s*[:=].*"#,
            r"https?://[^/\s@]+@",
        ]
        .iter()
        .map(|pattern| regex::Regex::new(pattern).unwrap())
        .collect()
    }) {
        text = pattern.replace_all(&text, "[REDACTED]").into_owned();
    }
    text.chars()
        .flat_map(|c| {
            if c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}') {
                c.escape_default().collect::<Vec<_>>()
            } else {
                vec![c]
            }
        })
        .collect()
}

fn clipped(text: &str, width: usize) -> String {
    // Conservatively count non-ASCII as two cells to avoid terminal line wrapping.
    let mut used = 0;
    text.chars()
        .take_while(|c| {
            used += if c.is_ascii() { 1 } else { 2 };
            used <= width
        })
        .collect()
}

fn clear(panel: &mut Panel, output: &mut impl Write) {
    for _ in 0..panel.drawn {
        let _ = write!(output, "\x1b[1A\r\x1b[2K");
    }
    panel.drawn = 0;
}

/// Clear before ordinary output or prompts; the next status restarts the panel.
pub fn suspend() {
    if let Some(panel) = PANEL.lock().unwrap().as_mut() {
        let mut output = io::stderr().lock();
        clear(panel, &mut output);
        panel.lines.clear();
        panel.waiting = false;
        let _ = output.flush();
    }
}

/// Retain the last visible diagnostics on failure instead of erasing them.
pub fn retain() {
    if let Some(panel) = PANEL.lock().unwrap().as_mut() {
        panel.drawn = 0;
        panel.lines.clear();
        panel.waiting = false;
    }
}

pub fn status(message: &str) {
    panel_status(message, false);
}

/// Replace the previous wait indicator rather than filling the panel with timers.
pub fn waiting(message: &str) {
    panel_status(message, true);
}

fn panel_status(message: &str, waiting: bool) {
    let safe = sanitize(message);
    let mut state = PANEL.lock().unwrap();
    let Some(panel) = state.as_mut() else {
        eprintln!("{safe}");
        return;
    };
    let mut output = io::stderr().lock();
    if !panel.live {
        let _ = writeln!(output, "{safe}");
    } else {
        let (height, width) = dimensions();
        clear(panel, &mut output);
        if panel.waiting {
            panel.lines.pop_back();
        }
        panel.lines.push_back(safe);
        panel.waiting = waiting;
        while panel.lines.len() > height {
            panel.lines.pop_front();
        }
        for index in 0..height {
            let line = panel.lines.get(index).map(String::as_str).unwrap_or("");
            let _ = writeln!(output, "{}", paint(&clipped(line, width), "36", true));
        }
        panel.drawn = height;
    }
    let _ = output.flush();
}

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
    suspend();
    let message = sanitize(message);
    println!("{}", paint(&message, "36", io::stdout().is_terminal()));
    let _ = io::stdout().flush();
}

pub fn highlight(message: &str) -> String {
    paint(message, "1;36", io::stdout().is_terminal())
}

/// Shared completion layout, using the same palette and numbered steps as init.
pub fn summary(title: &str, details: &[(&str, &str)], notes: &[&str], steps: &[&str]) {
    suspend();
    print!(
        "{}",
        summary_text(title, details, notes, steps, io::stdout().is_terminal())
    );
    let _ = io::stdout().flush();
}

fn summary_text(
    title: &str,
    details: &[(&str, &str)],
    notes: &[&str],
    steps: &[&str],
    terminal: bool,
) -> String {
    let mut text = format!("\n{}\n", paint(title, "32", terminal));
    for (label, value) in details {
        text.push_str(&format!("{label}: {}\n", paint(value, "1;36", terminal)));
    }
    for note in notes {
        text.push_str(&format!("{}\n", paint(note, "33", terminal)));
    }
    if !steps.is_empty() {
        text.push_str(&format!("\n{}\n", paint("Next:", "1;36", terminal)));
        for (index, step) in steps.iter().enumerate() {
            text.push_str(&format!("{}. {step}\n", index + 1));
        }
    }
    text
}

/// Diagnostic check results stay on stdout, including unsuccessful doctor checks.
pub fn check(message: &str, ok: Option<bool>) {
    suspend();
    let color = match ok {
        Some(true) => "32",
        Some(false) => "31",
        None => "33",
    };
    println!("{}", paint(message, color, io::stdout().is_terminal()));
}

pub fn success(message: &str) {
    suspend();
    println!("{}", paint(message, "32", io::stdout().is_terminal()));
}

pub fn warning(message: &str) {
    suspend();
    eprintln!("{}", paint(message, "33", io::stderr().is_terminal()));
}

pub fn failure(message: &str) {
    suspend();
    // Preserve line breaks in structured errors while escaping untrusted controls.
    let message = message.lines().map(sanitize).collect::<Vec<_>>().join("\n");
    eprintln!("{}", paint(&message, "31", io::stderr().is_terminal()));
}

pub fn prompt(message: &str) {
    suspend();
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
    fn bounded_redraw_reuses_rows_and_clears_on_exit() {
        let mut panel = super::Panel {
            lines: Default::default(),
            drawn: 5,
            live: true,
            verbose: false,
            waiting: false,
        };
        let mut output = Vec::new();
        super::clear(&mut panel, &mut output);
        assert_eq!(
            String::from_utf8(output).unwrap(),
            "\x1b[1A\r\x1b[2K".repeat(5)
        );
        assert_eq!(panel.drawn, 0);
        assert_eq!(super::clipped("abcdef", 3), "abc");
        assert_eq!(super::clipped("界界界", 4), "界界");
    }

    #[test]
    fn untrusted_output_is_escaped_and_credentials_redacted() {
        let safe = super::sanitize("ghp_abcdef token=hello https://user:pass@host/\x1b[2J\r");
        assert!(!safe.contains("abcdef"));
        assert!(!safe.contains("hello"));
        assert!(!safe.contains("user:pass"));
        assert!(!safe.contains('\x1b'));
        assert!(!safe.contains('\r'));
    }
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

    #[test]
    fn summaries_have_labeled_details_notes_and_numbered_next_steps() {
        let text = super::summary_text(
            "Added fixture.",
            &[("Definition", "packages/fixture/PKGBUILD")],
            &["No commit, push, or publication."],
            &["Review git diff.", "Run caur validate --build."],
            false,
        );
        assert_eq!(
            text,
            "\nAdded fixture.\nDefinition: packages/fixture/PKGBUILD\n\
             No commit, push, or publication.\n\nNext:\n\
             1. Review git diff.\n2. Run caur validate --build.\n"
        );
        assert!(!text.contains('\x1b'));
        assert!(!super::summary_text("Done.", &[], &[], &[], false).contains("Next:"));
    }
}
