import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "lib"))

import LoLStreamingToolv2 as streaming
import LoL_AI_Comment as commentary
import htc_display


class MigrationTests(unittest.TestCase):
    def test_module_and_checkbox_states_use_project_directory(self):
        app = streaming.App.__new__(streaming.App)
        app.module_vars = {"example": SimpleNamespace(get=lambda: True)}
        app.checkbox_vars = {"example": SimpleNamespace(get=lambda: False)}
        original_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as project, tempfile.TemporaryDirectory() as cwd:
            try:
                os.chdir(cwd)
                with patch.object(app, "get_base_path", return_value=Path(project)):
                    app.save_module_states()
                    app.save_checkbox_states()
                    self.assertEqual(app.load_module_states(), {"example": True})
                    self.assertEqual(app.load_checkbox_states(), {"example": False})
                self.assertFalse((Path(cwd) / "env").exists())
            finally:
                os.chdir(original_cwd)

    def test_commentary_reads_local_key_and_prompts(self):
        with tempfile.TemporaryDirectory() as project:
            base = Path(project)
            (base / "key").mkdir()
            (base / "test").mkdir()
            (base / "key" / "groq_api_key.txt").write_text("test-key", encoding="utf-8")
            (base / "test" / "SYSTEM_PROMPT.txt").write_text("prompt", encoding="utf-8")
            with patch.object(commentary, "get_base_path", return_value=base), \
                    patch.object(commentary, "OpenAI") as client:
                client.return_value.chat.completions.create.return_value.choices = [
                    SimpleNamespace(message=SimpleNamespace(content=" result "))
                ]
                self.assertEqual(commentary.fileread(None, "SYSTEM_PROMPT.txt"), "prompt")
                self.assertEqual(commentary.generate_commentary("", "", "", "model", "", []), "result")
                self.assertEqual(client.call_args.kwargs["api_key"], "test-key")
                commentary.filewrite(None, "output", "Loop")
                self.assertEqual((base / "test" / "LoL_.txt").read_text(encoding="utf-8"), "output")

    def test_spreadsheet_uses_project_key(self):
        with tempfile.TemporaryDirectory() as project:
            base = Path(project)
            (base / "key").mkdir()
            (base / "key" / "htc_spreadsheet_id.txt").write_text("example-id", encoding="utf-8")
            with patch.object(htc_display, "get_base_path", return_value=base), \
                    patch.object(htc_display.ServiceAccountCredentials, "from_json_keyfile_name",
                                 return_value=object()) as load_key, \
                    patch.object(htc_display.gspread, "authorize") as authorize, \
                    patch.object(htc_display, "build"):
                worksheet = authorize.return_value.open_by_key.return_value.worksheet.return_value
                worksheet.get_all_values.return_value = [["champion"]]
                worksheet._properties = {"sheetId": 1}
                htc_display.filter_spreadsheet("champion")
                authorize.return_value.open_by_key.assert_called_once_with("example-id")
            self.assertEqual(load_key.call_args.args[0], base / "key" / "service_account.json")


if __name__ == "__main__":
    unittest.main()
