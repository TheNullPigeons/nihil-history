import subprocess
import sys
import unittest
from unittest.mock import patch

from typer.testing import CliRunner

from nihil_history import cli, tui


class TuiCliTests(unittest.TestCase):
    def test_short_help_on_commands(self):
        for command in ([], ["tui"], ["hosts"], ["hosts", "add"], ["creds", "list"]):
            with self.subTest(command=command), \
                 patch.object(cli, "ensure_default_engagement"), \
                 patch.object(cli, "require_engagement"), \
                 patch.object(cli, "import_nxc_db"), \
                 patch.object(cli, "NihilHistoryTUI") as app:
                result = CliRunner().invoke(cli.app, [*command, "-h"])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertIn("Usage:", result.output)
                app.assert_not_called()

    def test_tui_mode_flag(self):
        for flags, inline in (([], True), (["--full"], False)):
            with self.subTest(flags=flags), \
                 patch.object(cli, "ensure_default_engagement"), \
                 patch.object(cli, "require_engagement"), \
                 patch.object(cli, "import_nxc_db"), \
                 patch.object(cli, "NihilHistoryTUI") as app:
                result = CliRunner().invoke(cli.app, ["tui", *flags])
                self.assertEqual(result.exit_code, 0, result.output)
                app.return_value.run.assert_called_once_with(inline=inline)

    def test_nhit_mode_flag(self):
        for command, flags, inline in (("nhit", [], True), ("nhit", ["--full"], False),
                                       ("nhitf", [], False), ("nhitf", ["--full"], False)):
            with self.subTest(command=command, flags=flags), \
                 patch("sys.argv", [command, *flags]), \
                 patch.object(tui, "NihilHistoryTUI") as app:
                tui.main()
                app.return_value.run.assert_called_once_with(inline=inline)

    def test_nhit_help_and_invalid_options_do_not_start_ui(self):
        for flags, exit_code in ((["--help"], 0), (["-h"], 0), (["--invalid"], 2)):
            with self.subTest(flags=flags), \
                 patch("sys.argv", ["nhit", *flags]), \
                 patch.object(tui, "NihilHistoryTUI") as app, \
                 self.assertRaises(SystemExit) as result:
                tui.main()
            self.assertEqual(result.exception.code, exit_code)
            app.assert_not_called()

    def test_nhit_entry_point_does_not_import_the_backend(self):
        # The first frame must not wait for sqlalchemy/alembic: they load in on_ready.
        code = "import sys, nihil_history.tui; print(sorted({'sqlalchemy', 'alembic', 'typer'} & set(sys.modules)))"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
