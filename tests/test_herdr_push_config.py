"""Exercise the actual remote shell payload with mocked SSH and Herdr."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class HerdrPushConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.repo = base / "dotfiles"
        self.script = self.repo / "bin/herdr-push-config"
        self.local = base / "local home"
        self.remote = base / "remote home"
        self.config_dir = self.remote / ".config/herdr"
        self.config = self.config_dir / "config.toml"
        self.ssh_log = base / "ssh.log"
        self.herdr_log = base / "herdr.log"
        self.remote_herdr = self.remote / ".local/bin/herdr"
        mocks = base / "mocks"
        self.script.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "bin/herdr-push-config", self.script)
        shutil.copytree(ROOT / "settings", self.repo / "settings")
        self.local.mkdir()
        self.env = {
            "PATH": f"{mocks}:/usr/bin:/bin",
            "HOME": str(self.local),
            "REMOTE_HOME": str(self.remote),
            "SSH_LOG": str(self.ssh_log),
            "HERDR_LOG": str(self.herdr_log),
        }
        self.mock(mocks / "ssh", '''
            printf '%s\\n' "$1" "$2" "$3" >> "$SSH_LOG"
            [ "$1 $2" = '-T --' ] && [ "$#" -eq 4 ] || exit 90
            export HOME="$REMOTE_HOME"
            cd "$HOME" || exit 91
            exec /bin/sh -c "$4"
        ''')
        self.mock(self.remote_herdr, '''
            echo "$*" >> "$HERDR_LOG"
            case "$*" in
              "config check") [ -s "$HERDR_CONFIG_PATH" ] && [ -z "$REJECT_CONFIG" ] ;;
              "plugin list")
                for plugin in "$HOME"/installed/*; do
                  [ -f "$plugin" ] || continue
                  printf 'github:%s@ref\\n' "$(cat "$plugin")"
                done ;;
              "plugin install -y "*)
                [ "$4" != "$FAIL_PLUGIN" ] || exit 1
                mkdir -p "$HOME/installed"
                printf '%s' "$4" > "$HOME/installed/$(echo "$4" | tr / _)" ;;
              *) exit 92 ;;
            esac
        ''')
        self.plugins = [line for line in self.source("herdr-plugins.txt").read_text().splitlines()
                        if line and not line.startswith("#")]

    def source(self, filename):
        return self.repo / "settings" / filename

    def mock(self, path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def push(self, *args, code=0):
        result = subprocess.run([self.script, *args], cwd=self.local,
                                env=self.env, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def test_copies_settings_and_installs_only_missing_plugins(self):
        # Simulate Radar rewriting the local checkout with a machine-specific path.
        source = self.source("herdr.toml.symlink")
        portable = source.read_text()
        source.write_text(portable.replace("$HOME/", f"{self.local}/", 1))
        self.config_dir.mkdir(parents=True)
        (self.config_dir / "session.json").write_text("leave me alone")
        (self.remote / "installed").mkdir()
        (self.remote / "installed/radar").write_text(self.plugins[0])

        self.push("user@server")

        self.assertEqual(self.ssh_log.read_text().splitlines(), ["-T", "--", "user@server"])
        self.assertEqual(self.config.read_text(), portable)
        self.assertEqual((self.config_dir / "session.json").read_text(), "leave me alone")
        expected = {
            "hhdebb.herdr-radar/config.toml": "herdr-radar.toml.symlink",
            "hhdebb.herdr-radar/render.cjs": "herdr-radar-render.cjs",
            "persiyanov.reviewr/config.toml": "herdr-reviewr.toml.symlink",
            "worktrunk/config.toml": "herdr-worktrunk.toml.symlink",
        }
        for target, source in expected.items():
            self.assertEqual((self.config_dir / "plugins/config" / target).read_bytes(),
                             self.source(source).read_bytes())
        self.assertEqual(self.herdr_log.read_text().splitlines(), [
            "config check", "plugin list", *(f"plugin install -y {repo}" for repo in self.plugins[1:]),
        ])
        self.herdr_log.write_text("")
        self.push("ssh-alias")
        self.assertEqual(self.herdr_log.read_text().splitlines(), ["config check", "plugin list"])
        self.assertEqual(list(self.config_dir.rglob("*.backup.*")), [])

    def test_backs_up_custom_config_without_overwriting_symlink_target(self):
        self.env["XDG_CONFIG_HOME"] = str(self.remote / "xdg")
        custom = self.remote / "custom.toml"
        self.env["HERDR_CONFIG_PATH"] = str(custom)
        original = self.remote / "old.toml"
        original.write_text("# remote config\n")
        custom.symlink_to(original.name)

        self.push("server")

        self.assertFalse(custom.is_symlink())
        self.assertEqual(custom.read_bytes(), self.source("herdr.toml.symlink").read_bytes())
        backup, = self.remote.glob("custom.toml.backup.*")
        self.assertEqual(backup.readlink(), Path(original.name))
        self.assertEqual(original.read_text(), "# remote config\n")
        self.assertTrue((self.remote / "xdg/herdr/plugins/config/worktrunk/config.toml").is_file())
        self.assertFalse(self.config.exists())

    def test_missing_herdr_and_invalid_config_do_not_copy_files(self):
        self.env["REJECT_CONFIG"] = "1"
        self.push("server", code=1)
        self.assertEqual(self.herdr_log.read_text(), "config check\n")
        self.assertFalse(self.config_dir.exists())
        self.remote_herdr.unlink()
        result = self.push("server", code=1)
        self.assertIn("install Herdr on the remote host", result.stderr)
        self.assertFalse(self.config_dir.exists())

    def test_reports_plugin_failure_and_attempts_remaining_plugins(self):
        self.env["FAIL_PLUGIN"] = self.plugins[0]
        result = self.push("server", code=1)
        self.assertIn(f"could not install {self.plugins[0]}", result.stderr)
        self.assertIn(f"plugin install -y {self.plugins[-1]}", self.herdr_log.read_text())

    def test_rejects_missing_or_option_like_target(self):
        self.push(code=2)
        self.push("-oProxyCommand=ignored", code=2)
        self.push("--help")
        self.assertFalse(self.ssh_log.exists())


if __name__ == "__main__":
    unittest.main()
