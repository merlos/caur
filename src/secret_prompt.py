"""Terminal-only secret input for the Rust CLI; stdout is a private pipe."""

import io
import os
import signal
import sys
import termios


def interrupted(signum, _frame):
    raise SystemExit(128 + signum)


def read_hidden(terminal, label):
    original = termios.tcgetattr(terminal)
    hidden = original.copy()
    hidden[3] &= ~(termios.ECHO | termios.ECHONL)
    try:
        termios.tcsetattr(terminal, termios.TCSAFLUSH, hidden)
        terminal.write(label)
        terminal.flush()
        value = terminal.readline()
        if not value:
            raise ValueError("input ended")
        return value.rstrip("\r\n")
    finally:
        termios.tcsetattr(terminal, termios.TCSAFLUSH, original)
        terminal.write("\n")
        terminal.flush()


def main():
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupted)
    # Never fall back to echoed input or redirected stdin.
    with io.TextIOWrapper(
        io.FileIO("/dev/tty", "r+"), encoding="utf-8", line_buffering=True
    ) as terminal:
        if not os.isatty(terminal.fileno()):
            raise ValueError("terminal required")
        value = read_hidden(terminal, sys.argv[1] + ": ")
        if not value or "\x00" in value:
            raise ValueError("invalid secret")
        if sys.argv[2] == "confirm":
            if read_hidden(terminal, "Confirm signing-key passphrase: ") != value:
                raise ValueError("passphrases differ")
        sys.stdout.write(value)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyboardInterrupt):
        # Do not expose input or exception details.
        sys.stderr.write("Secret input cancelled, empty, mismatched, or unavailable.\n")
        sys.exit(1)
