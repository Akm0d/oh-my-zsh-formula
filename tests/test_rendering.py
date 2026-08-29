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
                "user.info": lambda username: SimpleNamespace(
                    home=f"/home/{username}",
                    gid={"akmod": 20, "root": 0}.get(username, 1000),
                ),
                "file.gid_to_group": lambda gid: {
                    20: "staff",
                    0: "wheel",
                }.get(gid, "users"),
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


def render_zshrc(limit, plugins=None):
    return jinja2.Environment().from_string(ZSHRC_TEMPLATE).render(
        home="$HOME",
        theme="robbyrussell",
        disable_auto_update=True,
        disable_update_prompt=False,
        disable_untracked_files_dirty=False,
        plugins=[] if plugins is None else plugins,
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

    def test_plugin_string_is_normalized(self):
        _, data = render_init({"oh-my-zsh": {"plugins": "git ssh tmux"}})
        self.assertEqual(
            managed_arguments(data, "zshrc_global")["plugins"],
            ["git", "ssh", "tmux"],
        )
        rendered = render_zshrc(1000, ["git", "ssh", "tmux"])
        self.assertIn("plugins=(\n\n  git\n\n  ssh\n\n  tmux\n\n)", rendered)

    def test_plugin_list_is_normalized(self):
        _, data = render_init({"oh-my-zsh": {"plugins": ["git", "ssh"]}})
        self.assertEqual(
            managed_arguments(data, "zshrc_global")["plugins"], ["git", "ssh"]
        )

    def test_missing_plugins_render_an_empty_array(self):
        _, data = render_init({"oh-my-zsh": {}})
        self.assertEqual(managed_arguments(data, "zshrc_global")["plugins"], [])
        rendered = render_zshrc(1000)
        self.assertIn("plugins=(\n\n)", rendered)
        self.assertNotIn("plugins=({})", rendered)

    def test_malformed_plugins_have_intentional_errors(self):
        for value in ({"git": True}, 42, False):
            with self.subTest(value=value), self.assertRaisesRegex(
                IntentionalPillarError,
                "must be a whitespace-delimited string or a list",
            ):
                render_init({"oh-my-zsh": {"plugins": value}})

        with self.assertRaisesRegex(IntentionalPillarError, "must be a string"):
            render_init({"oh-my-zsh": {"plugins": ["git", {"ssh": True}]}})

    def test_malformed_pillar_has_intentional_error(self):
        for value in ("broken", [], 42, False):
            with self.subTest(value=value), self.assertRaisesRegex(
                IntentionalPillarError,
                "Pillar 'oh-my-zsh' must be a mapping; received malformed data",
            ):
                render_init({"oh-my-zsh": value})

    def test_history_hook_uses_add_zsh_hook_and_preserves_terminal_newline(self):
        rendered = render_zshrc(1000)
        self.assertIn("local history_line=${1%$'\\n'}", rendered)
        self.assertIn("add-zsh-hook zshaddhistory _history_filter_long_commands", rendered)
        self.assertNotIn(
            "${zshaddhistory_functions[(Ie)_history_filter_long_commands]} == 0",
            rendered,
        )
        self.assertNotIn("zshaddhistory()", rendered)

    def test_oh_my_zsh_self_update_is_disabled(self):
        self.assertIn("zstyle ':omz:update' mode disabled", render_zshrc(1000))

    def test_git_latest_manages_existing_canonical_checkouts(self):
        _, data = render_init({"oh-my-zsh": {"users": {"akmod": {}}}})
        user_git = data["clone_oh_my_zsh_repo_akmod"]["git.latest"]
        global_git = data["clone_oh_my_zsh_repo_global"]["git.latest"]
        self.assertIn(
            {"name": "https://github.com/ohmyzsh/ohmyzsh.git"}, user_git
        )
        self.assertIn({"user": "akmod"}, user_git)
        self.assertIn({"force_reset": "remote-changes"}, user_git)
        self.assertIn(
            {"name": "https://github.com/ohmyzsh/ohmyzsh.git"}, global_git
        )
        self.assertIn({"force_reset": "remote-changes"}, global_git)
        self.assertFalse(any("unless" in item for item in user_git if isinstance(item, dict)))
        self.assertFalse(any("unless" in item for item in global_git if isinstance(item, dict)))

    def test_user_group_defaults_to_primary_gid_group(self):
        _, data = render_init({"oh-my-zsh": {"users": {"akmod": {}}}})

        permissions = data["set_oh_my_zsh_folder_and_file_permissions_akmod"][
            "file.directory"
        ]
        zshrc = data["zshrc_akmod"]["file.managed"]

        self.assertIn({"group": "staff"}, permissions)
        self.assertIn({"group": "staff"}, zshrc)

    def test_explicit_user_group_overrides_primary_group(self):
        _, data = render_init(
            {"oh-my-zsh": {"users": {"akmod": {"group": "admin"}}}}
        )

        permissions = data["set_oh_my_zsh_folder_and_file_permissions_akmod"][
            "file.directory"
        ]
        zshrc = data["zshrc_akmod"]["file.managed"]

        self.assertIn({"group": "admin"}, permissions)
        self.assertIn({"group": "admin"}, zshrc)

    def test_user_checkout_ignores_formula_created_mode_noise(self):
        _, data = render_init({"oh-my-zsh": {"users": {"akmod": {}}}})
        config = data["ignore_formula_created_filemode_changes_akmod"][
            "git.config_set"
        ]
        permissions = data["set_oh_my_zsh_folder_and_file_permissions_akmod"][
            "file.directory"
        ]
        self.assertIn({"name": "core.fileMode"}, config)
        self.assertIn({"value": "false"}, config)
        recurse = next(item["recurse"] for item in permissions if "recurse" in item)
        self.assertEqual(recurse, ["user", "group"])


if __name__ == "__main__":
    unittest.main()
