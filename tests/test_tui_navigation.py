from types import SimpleNamespace
import unittest
from unittest.mock import patch

from textual.containers import VerticalScroll
from textual.coordinate import Coordinate
from textual.widgets import DataTable, Input, Markdown, TabbedContent

from nihil_history.tui import (
    EngagementScreen, HelpScreen, MultiFieldScreen, NihilHistoryTUI, QuickInputScreen,
    _fuzzy_match, _match_credential,
)


class SearchTests(unittest.TestCase):
    def test_fuzzy_search_matches_subsequences_across_fields(self):
        self.assertTrue(_fuzzy_match("adm north", "administrator", "NORTH.LOCAL"))
        self.assertFalse(_fuzzy_match("adm south", "administrator", "NORTH.LOCAL"))
        self.assertFalse(_fuzzy_match("ess", "Guest", "NORTH.SEVENKINGDOMS.LOCAL", "aad3b435"))
        self.assertTrue(_match_credential("administrator a3b5 cec", ("Administrator", "ESSOS.LOCAL"),
                                          ("aad3b435...cec24da",)))
        # Same letters in another order are not a match: "administrator" is not in this domain.
        self.assertFalse(_match_credential("administrator", ("guest", "NORTH.SEVENKINGDOMS.LOCAL"), ("",)))
        self.assertFalse(_match_credential("administrator add3 cec", ("Administrator", "NORTH.LOCAL"),
                                           ("aad3b435...dbd13e1c",)))


class TuiNavigationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.refresh_all = NihilHistoryTUI._refresh_all
        self.enterContext(patch("nihil_history.tui.ensure_default_engagement"))
        self.enterContext(patch("nihil_history.tui.require_engagement", return_value=SimpleNamespace(nxc_workspace=None, name="test")))
        self.nxc_sync = self.enterContext(patch("nihil_history.tui.import_nxc_db"))
        self.enterContext(patch("nihil_history.tui.load_config", return_value=SimpleNamespace(current_engagement="test")))
        self.enterContext(patch.object(NihilHistoryTUI, "_refresh_all"))

    async def test_startup_loads_data_and_syncs_nxc(self):
        app = NihilHistoryTUI()
        async with app.run_test() as pilot:
            await pilot.pause()
            self.nxc_sync.assert_called_once_with(workspace_name="test")
            NihilHistoryTUI._refresh_all.assert_called_once()

    async def test_engagement_new_accepts_a_and_n(self):
        app = NihilHistoryTUI()
        with patch("nihil_history.tui.engagement_init") as create:
            async with app.run_test() as pilot:
                manager = EngagementScreen("test", ["test"])
                app.push_screen(manager)
                await pilot.pause()
                for key in ("a", "n"):
                    await pilot.press(key)
                    self.assertIsInstance(app.screen, QuickInputScreen)
                    await pilot.press(*f"{key}-engagement", "enter")
                    create.assert_called_with(f"{key}-engagement")
                    self.assertIs(app.screen, manager)
                    self.assertIn(f"{key}-engagement", manager.existing)

    async def test_number_tabs_keep_table_focus(self):
        app = NihilHistoryTUI()
        async with app.run_test() as pilot:
            for key, tab in (("2", "hosts"), ("3", "targets"), ("4", "matrix"), ("1", "creds"),
                             ("f2", "hosts"), ("f3", "targets"), ("f4", "matrix"), ("f1", "creds")):
                await pilot.press(key)
                self.assertEqual(app.focused.id, f"{tab}_table")

    async def test_vertical_arrows_restore_table_focus_and_extend_selection(self):
        app = NihilHistoryTUI()
        async with app.run_test() as pilot:
            app.state.hosts = [SimpleNamespace(id=i, ip=f"10.10.10.{i}", hostname="host",
                                               operating_system="Windows", role=None, ca_name=None) for i in range(3)]
            app._apply_search()
            await pilot.press("2")
            table = app.query_one("#hosts_table", DataTable)
            app.query_one("TabbedContent Tabs").focus()
            await pilot.press("down")
            self.assertIs(app.focused, table)
            self.assertEqual(table.cursor_row, 1)
            await pilot.press("v", "down")
            self.assertEqual(table.get_cell_at(Coordinate(2, 0)), "▶")
            await pilot.press("up")
            self.assertEqual(table.get_cell_at(Coordinate(2, 0)), " ")

    async def test_host_widths_survive_form_refresh_in_inline_mode(self):
        app = NihilHistoryTUI()
        with patch.object(NihilHistoryTUI, "is_inline", property(lambda self: True)):
            async with app.run_test(size=(100, 24)) as pilot:
                hosts = [SimpleNamespace(id=8, ip="10.100.100.100", hostname="LLDAP01.example.test",
                                         operating_system="Windows Server 2022", role=None, ca_name=None)]
                self.enterContext(patch("nihil_history.tui.creds_list", return_value=[]))
                self.enterContext(patch("nihil_history.tui.hosts_list", return_value=hosts))
                self.enterContext(patch("nihil_history.tui.access_list", return_value=[]))
                self.enterContext(patch("nihil_history.tui.targets_list", return_value=[]))
                self.enterContext(patch.object(app, "_refresh_all", self.refresh_all.__get__(app)))
                app._refresh_all()
                await pilot.press("2")
                await pilot.pause()
                table = app.query_one("#hosts_table", DataTable)
                first_frames = []

                def refresh_before_layout(_):
                    app._refresh_all()
                    # Inline mode can paint the table before column measurement runs.
                    first_frames.append(table.render_line(1).text)

                for ip in ("10.100.100.100", "2001:db8:abcd:ffff:eeee:dddd:cccc:bbbb"):
                    hosts[0].ip = ip
                    app.push_screen(MultiFieldScreen("Edit host", [("IP", "", hosts[0].ip)]),
                                    callback=refresh_before_layout)
                    await pilot.pause()
                    await pilot.press("enter")
                    await pilot.pause()
                    for index, value in ((2, hosts[0].ip), (3, hosts[0].hostname), (4, hosts[0].operating_system)):
                        column = table.ordered_columns[index]
                        self.assertGreaterEqual(max(column.width, column.content_width), len(value))
                        self.assertIn(value, first_frames[-1])
                        self.assertIn(value, table.render_line(1).text)

    async def test_arrows_switch_tabs_from_initial_table_without_tab_key(self):
        app = NihilHistoryTUI()
        async with app.run_test() as pilot:
            self.assertEqual(app.focused.id, "creds_table")
            tabs = app.query_one(TabbedContent)
            for tab in ("hosts", "targets", "matrix", "creds"):
                await pilot.press("right")
                self.assertEqual(tabs.active, tab)
                self.assertEqual(app.focused.id, f"{tab}_table")
            await pilot.press("left")
            self.assertEqual(tabs.active, "matrix")
            await pilot.press("right")
            table = app.query_one("#creds_table", DataTable)
            table.add_column("User")
            table.add_rows([("first",), ("second",)])
            table.focus()
            await pilot.press("down")
            self.assertEqual(table.cursor_row, 1)
            await pilot.press("right", "left")
            self.assertIs(app.focused, table)
            self.assertEqual(table.cursor_row, 1)
            await pilot.press("up")
            self.assertEqual(table.cursor_row, 0)

    async def test_host_search_survives_set_and_edit(self):
        app = NihilHistoryTUI()
        hosts = [
            SimpleNamespace(id=i, ip=ip, hostname="host", operating_system=None, role=None, ca_name=None)
            for i, ip in enumerate(("192.168.38.1", "192.168.37.1", "192.168.37.2"), start=1)
        ]
        self.enterContext(patch("nihil_history.tui.creds_list", return_value=[]))
        self.enterContext(patch("nihil_history.tui.hosts_list", return_value=hosts))
        self.enterContext(patch("nihil_history.tui.access_list", return_value=[]))
        self.enterContext(patch("nihil_history.tui.targets_list", return_value=[]))
        self.enterContext(patch.object(app, "_refresh_all", self.refresh_all.__get__(app)))
        hosts_set = self.enterContext(patch("nihil_history.tui.hosts_set"))
        hosts_update = self.enterContext(patch(
            "nihil_history.tui.hosts_update",
            side_effect=lambda **values: setattr(hosts[2], "ip", values["ip"]),
        ))

        async with app.run_test() as pilot:
            await pilot.press("2", "slash")
            bar = app.query_one("#search_bar", Input)
            bar.value = "192.168.37."
            await pilot.press("enter", "down", "s")
            table = app.query_one("#hosts_table", DataTable)
            hosts_set.assert_called_once_with(3)
            self.assertEqual(table.row_count, 2)
            self.assertEqual(table.cursor_row, 1)

            await pilot.press("e")
            app.screen.dismiss(["192.168.38.2", "host", "", "", ""])
            await pilot.pause()
            self.assertEqual(hosts_update.call_args.kwargs["host_id"], 3)
            self.assertEqual(bar.value, "192.168.37.")
            self.assertEqual(table.row_count, 1)
            self.assertEqual(table.cursor_row, 0)
            self.assertEqual(table.get_cell_at(Coordinate(0, 2)), "192.168.37.1")

    async def test_switching_after_search_restores_each_table_once(self):
        app = NihilHistoryTUI()
        async with app.run_test() as pilot:
            app.state.creds = [
                SimpleNamespace(id=i, username=name, domain=None, password=None,
                                hash=None, secret=None, source="test")
                for i, name in enumerate(("user", "other"))
            ]
            app._apply_search()
            app.action_search_open()
            bar = app.query_one("#search_bar", Input)
            bar.value = "user"
            await pilot.pause()
            self.assertEqual(app.query_one("#creds_table", DataTable).row_count, 1)
            with patch.object(app, "_render_creds", wraps=app._render_creds) as creds, \
                 patch.object(app, "_render_hosts", wraps=app._render_hosts) as hosts, \
                 patch.object(app, "_render_matrix", wraps=app._render_matrix) as matrix, \
                 patch.object(app, "_render_targets", wraps=app._render_targets) as targets:
                app.action_tab_next()
                await pilot.pause()
                self.assertEqual(app._search_query, "")
                self.assertEqual(bar.value, "")
                self.assertFalse(bar.display)
                self.assertEqual(app.query_one(TabbedContent).active, "hosts")
                self.assertEqual(app.query_one("#creds_table", DataTable).row_count, 2)
                for render in (creds, hosts, matrix, targets):
                    render.assert_called_once()

    async def test_tab_animation_uses_200_ms(self):
        app = NihilHistoryTUI()
        async with app.run_test() as pilot:
            await pilot.wait_for_scheduled_animations()
            underline = app.query_one("TabbedContent Underline")
            with patch.object(app.animator, "animate", wraps=app.animator.animate) as animate:
                await pilot.press("right")
                await pilot.wait_for_scheduled_animations()
                calls = [call for call in animate.call_args_list if call.args[0] is underline]
                self.assertEqual({call.kwargs["attribute"] for call in calls}, {"highlight_start", "highlight_end"})
                for call in calls:
                    self.assertEqual(call.kwargs["duration"], 0.2)

    async def test_help_is_scrollable_and_escape_restores_table_focus(self):
        for size in ((80, 24), (60, 16), (80, 10), (40, 8)):
            with self.subTest(size=size):
                app = NihilHistoryTUI()
                async with app.run_test(size=size) as pilot:
                    table = app.focused
                    await pilot.press("?")
                    self.assertIsInstance(app.screen, HelpScreen)
                    app.screen.query_one(Markdown)
                    scroll = app.screen.query_one("#help-scroll", VerticalScroll)
                    self.assertGreaterEqual(scroll.content_size.height, 3)
                    self.assertGreater(scroll.max_scroll_y, 0)
                    await pilot.press("j")
                    await pilot.wait_for_scheduled_animations()
                    self.assertGreater(scroll.scroll_y, 0)
                    await pilot.press("k")
                    await pilot.wait_for_scheduled_animations()
                    self.assertEqual(scroll.scroll_y, 0)
                    await pilot.press("pagedown")
                    await pilot.wait_for_scheduled_animations()
                    self.assertGreater(scroll.scroll_y, 0)
                    await pilot.press("G")
                    await pilot.wait_for_scheduled_animations()
                    self.assertEqual(scroll.scroll_y, scroll.max_scroll_y)
                    await pilot.press("g")
                    await pilot.wait_for_scheduled_animations()
                    self.assertEqual(scroll.scroll_y, 0)
                    await pilot.press("escape")
                    self.assertNotIsInstance(app.screen, HelpScreen)
                    self.assertIs(app.focused, table)
                    self.assertEqual(app.query_one(TabbedContent).active, "creds")

    async def test_help_can_close_with_question_mark_or_button(self):
        app = NihilHistoryTUI()
        async with app.run_test() as pilot:
            await pilot.press("?", "?")
            self.assertNotIsInstance(app.screen, HelpScreen)
            await pilot.press("?")
            await pilot.click("#help-close")
            self.assertNotIsInstance(app.screen, HelpScreen)

    async def test_arrows_still_move_cursor_in_search_and_forms(self):
        app = NihilHistoryTUI()
        async with app.run_test() as pilot:
            app.action_search_open()
            await pilot.pause()
            bar = app.query_one("#search_bar", Input)
            bar.value = "abc"
            bar.cursor_position = 2
            await pilot.press("left")
            self.assertEqual(bar.cursor_position, 1)
            await pilot.press("right")
            self.assertEqual(bar.cursor_position, 2)
            await pilot.press("up", "down")
            self.assertIs(app.focused, bar)
            self.assertEqual(app.query_one(TabbedContent).active, "creds")
            app._close_search()
            app.push_screen(QuickInputScreen("Test", ""))
            await pilot.pause()
            field = app.screen.query_one(Input)
            field.focus()
            field.value = "abc"
            field.cursor_position = 2
            await pilot.press("left")
            self.assertEqual(field.cursor_position, 1)
            await pilot.press("right")
            self.assertEqual(field.cursor_position, 2)
            await pilot.press("up", "down")
            self.assertIs(app.focused, field)


if __name__ == "__main__":
    unittest.main()
