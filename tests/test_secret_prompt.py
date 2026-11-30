"""Secure prompt checks using disposable controlling pseudo-terminals."""

import fcntl
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import sys
import termios
import time
import unittest


HELPER = Path(__file__).resolve().parents[1] / "src" / "secret_prompt.py"


class SecretPromptTests(unittest.TestCase):
    def run_prompt(self, entries, confirm=False, interrupt=None):
        master, slave = pty.openpty()
        original = termios.tcgetattr(slave)

        def terminal_session():
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

        child = subprocess.Popen(
            [sys.executable, "-I", str(HELPER), "Test secret", "confirm" if confirm else "once"],
            stdin=slave,
            stdout=subprocess.PIPE,
            stderr=slave,
            preexec_fn=terminal_session,
        )
        transcript = bytearray()

        def await_prompt(label):
            deadline = time.monotonic() + 5
            while label not in transcript:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                    self.fail("secure prompt did not appear")
                transcript.extend(os.read(master, 4096))
            flags = termios.tcgetattr(slave)[3]
            self.assertFalse(flags & (termios.ECHO | termios.ECHONL))

        try:
            await_prompt(b"Test secret: ")
            if interrupt is not None:
                child.send_signal(interrupt)
            else:
                for index, entry in enumerate(entries):
                    if index:
                        await_prompt(b"Confirm signing-key passphrase: ")
                    os.write(master, entry)
            output, _ = child.communicate(timeout=5)
            while select.select([master], [], [], 0)[0]:
                transcript.extend(os.read(master, 4096))
            self.assertEqual(termios.tcgetattr(slave), original)
            return child.returncode, output, bytes(transcript)
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()
            os.close(master)
            os.close(slave)

    def test_hidden_pat(self):
        code, output, transcript = self.run_prompt([b"private-pat-value\n"])
        self.assertEqual(code, 0)
        self.assertEqual(output, b"private-pat-value")
        self.assertNotIn(output, transcript)

    def test_new_passphrase_confirmation(self):
        code, output, transcript = self.run_prompt(
            [b" private passphrase \n", b" private passphrase \n"], confirm=True
        )
        self.assertEqual(code, 0)
        self.assertEqual(output, b" private passphrase ")
        self.assertNotIn(output, transcript)

    def test_mismatch_does_not_export_secret(self):
        code, output, transcript = self.run_prompt(
            [b"first-private-value\n", b"second-private-value\n"], confirm=True
        )
        self.assertNotEqual(code, 0)
        self.assertEqual(output, b"")
        self.assertNotIn(b"first-private-value", transcript)
        self.assertNotIn(b"second-private-value", transcript)

    def test_empty_input(self):
        code, output, _ = self.run_prompt([b"\n"])
        self.assertNotEqual(code, 0)
        self.assertEqual(output, b"")

    def test_eof(self):
        code, output, _ = self.run_prompt([b"\x04"])
        self.assertNotEqual(code, 0)
        self.assertEqual(output, b"")

    def test_ctrl_c_restores_terminal(self):
        code, output, _ = self.run_prompt([b"\x03"])
        self.assertNotEqual(code, 0)
        self.assertEqual(output, b"")

    def test_termination_restores_terminal(self):
        code, output, _ = self.run_prompt([], interrupt=signal.SIGTERM)
        self.assertNotEqual(code, 0)
        self.assertEqual(output, b"")

    def test_hangup_restores_terminal(self):
        code, output, _ = self.run_prompt([], interrupt=signal.SIGHUP)
        self.assertNotEqual(code, 0)
        self.assertEqual(output, b"")

    def test_no_terminal_has_no_echoed_fallback(self):
        result = subprocess.run(
            [sys.executable, "-I", str(HELPER), "Test secret", "once"],
            input=b"must-not-be-read\n",
            capture_output=True,
            start_new_session=True,
            timeout=5,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"must-not-be-read", result.stderr)
