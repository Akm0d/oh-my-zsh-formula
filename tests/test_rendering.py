import unittest
from pathlib import Path
from types import SimpleNamespace

import jinja2
import yaml


ROOT = Path(__file__).resolve().parents[1]
INIT_TEMPLATE = (ROOT / "oh-my-zsh" / "init.sls").read_text()
ZSHRC_TEMPLATE = (ROOT / "oh-my-zsh" / "files" / ".zshrc.jinja2").read_text()


class IntentionalPillarError(Exception):
    pass


class SaltFunctions(dict):
    def __init__(self, pillar):
        super().__init__(
            {
                "pillar.get": lambda key, default=None: pillar.get(key, default),
                "test.exception": self._raise,
                "user.info": lambda username: SimpleNamespace(home=f"/home/{username}"),
                "file.file_exists": lambda path: False,
            }
        )

    @staticmethod
    def _raise(message):
        raise IntentionalPillarError(message)


def render_init(pillar):
    rendered = jinja2.Environment().from_string(INIT_TEMPLATE).render(
        salt=SaltFunctions(pillar)
    )
    return rendered, yaml.safe_load(rendered)


def render_zshrc(limit):
    return jinja2.Environment().from_string(ZSHRC_TEMPLATE).render(
        home="$HOME",
        theme="robbyrussell",
        disable_auto_update=True,
        disable_update_prompt=False,
        disable_untracked_files_dirty=False,
        plugins="git",
        history_max_command_length=limit,
    )


def managed_arguments(data, state_id):
    for item in data[state_id]["file.managed"]:
        if isinstance(item, dict) and "context" in item:
            # Salt's state argument list permits the context keys in the same
            # mapping as the context marker, as used by this legacy formula.
            return item
    raise AssertionError(f"No template context found for {state_id}")


class FormulaRenderingTest(unittest.TestCase):
    def test_missing_pillar_compiles(self):
        rendered, data = render_init({})
        self.assertNotIn("zshrc_akmod", rendered)
        self.assertIn("zshrc_global", data)

    def test_empty_and_none_pillars_compile(self):
        for value in ({}, None):
            with self.subTest(value=value):
                rendered, data = render_init({"oh-my-zsh": value})
                self.assertNotIn("zshrc_akmod", rendered)
                self.assertIn("zshrc_global", data)

    def test_global_history_limit_is_rendered(self):
        rendered, data = render_init(
            {
                "oh-my-zsh": {
                    "users": {"akmod": {"theme": "flazz"}},
                    "history-max-command-length": 1000,
                }
            }
        )
        self.assertEqual(
            managed_arguments(data, "zshrc_akmod")["history_max_command_length"], 1000
        )
        self.assertIn("<= 1000", render_zshrc(1000))

    def test_per_user_history_limit_overrides_global(self):
        _, data = render_init(
            {
                "oh-my-zsh": {
                    "users": {"akmod": {"history-max-command-length": 2000}},
                    "history-max-command-length": 1000,
                }
            }
        )
        self.assertEqual(
            managed_arguments(data, "zshrc_akmod")["history_max_command_length"], 2000
        )

    def test_malformed_pillar_has_intentional_error(self):
        for value in ("broken", [], 42, False):
            with self.subTest(value=value), self.assertRaisesRegex(
                IntentionalPillarError,
                "Pillar 'oh-my-zsh' must be a mapping; received malformed data",
            ):
                render_init({"oh-my-zsh": value})

    def test_history_hook_is_guarded_and_preserves_terminal_newline(self):
        rendered = render_zshrc(1000)
        self.assertIn("local history_line=${1%$'\\n'}", rendered)
        self.assertIn("add-zsh-hook zshaddhistory _history_filter_long_commands", rendered)
        self.assertIn(
            "${zshaddhistory_functions[(Ie)_history_filter_long_commands]} == 0",
            rendered,
        )
        self.assertNotIn("zshaddhistory()", rendered)


if __name__ == "__main__":
    unittest.main()
