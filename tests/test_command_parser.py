import unittest
from src.core.command_parser import Command, CommandSyntaxError, parse_command


class ParserTests(unittest.TestCase):
    def test_global_commands(self):
        for action in ("help", "list", "exit"):
            self.assertEqual(parse_command(action), Command(action))

    def test_power_and_normalization(self):
        self.assertEqual(parse_command(" TURN  ON TV "), Command("power", "tv", True))
        self.assertEqual(parse_command("turn off light"), Command("power", "light", False))

    def test_status_and_mute(self):
        self.assertEqual(parse_command("status demo-tv"), Command("status", "demo-tv"))
        self.assertEqual(parse_command("mute tv"), Command("mute", "tv", True))
        self.assertEqual(parse_command("unmute tv"), Command("mute", "tv", False))

    def test_numeric_commands(self):
        self.assertEqual(parse_command("set tv volume 0"), Command("volume", "tv", 0))
        self.assertEqual(parse_command("set light brightness 100"), Command("brightness", "light", 100))

    def test_invalid_inputs(self):
        for text in ("", "turn on", "help extra", "set tv volume 101",
                     "set tv volume -1", "set tv volume 1.5", "set tv volume true",
                     "set tv volume 1_0", "turn on tv; exit", "x"*257, None):
            with self.subTest(text=text):
                with self.assertRaises(CommandSyntaxError):
                    parse_command(text)
