import unittest
from src.cli import build_dispatcher, run_cli


class CLITests(unittest.TestCase):
    def test_invalid_input_does_not_end_session(self):
        commands = iter(["bad command", "turn on tv", "status tv", "exit"])
        output = []
        run_cli(build_dispatcher(), lambda prompt: next(commands), output.append)
        self.assertIn("Error:", output[1])
        self.assertIn('"powered": true', output[2])
        self.assertIn('"powered": true', output[3])
        self.assertEqual(output[-1], "JARVIS: Shutting down.")

    def test_eof_and_interrupt(self):
        for exception in (EOFError, KeyboardInterrupt):
            def read(prompt):
                raise exception()
            output = []
            run_cli(build_dispatcher(), read, output.append)
            self.assertEqual(output[-1], "JARVIS: Shutting down.")
