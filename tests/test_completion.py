"""Exercise the read-only completion protocol through the installed CLI."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]


class CompletionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prefix = tempfile.TemporaryDirectory()
        cls.addClassCleanup(prefix.cleanup)
        home = Path(prefix.name)
        config = home / "user config"
        env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(config)}
        subprocess.run([PACKAGE / "install.sh", "--prefix", home / "tools"], env=env,
                       check=True, capture_output=True)
        cls.pub = home / "tools/bin/pub"
        cls.completion = config / "pub/pub.bash"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "public checkout"
        self.env = {**os.environ, "HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / "xdg")}
        subprocess.run(["git", "init", "-q", self.root], env=self.env, check=True)
        (self.root / ".gitignore").write_text("/publist.toml\n*.git\n")
        self.manifest = self.root / "publist.toml"
        self.manifest.write_text("""\
[[file]]
name = "draft 笔记"
src = "~/notes.md"
[[file.edition]]
name = "full"
dst = "full.md"
[[file.edition]]
name = "简版"
dst = "short.md"

[[file]]
name = "other"
src = "~/other.txt"
[[file.edition]]
name = "only"
dst = "other.txt"
""")

    def complete(self, *words, cwd=None):
        result = subprocess.run([self.pub, "__complete", *words], cwd=cwd or self.root,
                                env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout.splitlines()

    def test_completion_lives_in_config_and_is_linked_for_autoload(self):
        autoload = self.pub.parents[1] / "share/bash-completion/completions/pub"
        self.assertTrue(self.completion.is_file())
        self.assertFalse(self.completion.is_symlink())
        self.assertTrue(autoload.is_symlink())
        self.assertEqual(autoload.resolve(), self.completion)

    def test_reinstall_uses_config_fallback_and_preserves_settings(self):
        config = self.home / ".config/pub"
        config.mkdir(parents=True)
        settings = config / ".pubconfig"
        settings.write_text("# existing settings\n")
        completion = config / "pub.bash"
        autoload = self.home / ".local/share/bash-completion/completions/pub"
        for xdg in (None, "", "relative"):
            with self.subTest(xdg=xdg):
                env = self.env.copy()
                env.pop("PREFIX", None)
                completion.unlink(missing_ok=True)  # Later installs must repair a dangling link.
                if xdg is None:
                    env.pop("XDG_CONFIG_HOME")
                else:
                    env["XDG_CONFIG_HOME"] = xdg
                subprocess.run([PACKAGE / "install.sh"], cwd=self.home, env=env, check=True, capture_output=True)
                self.assertEqual(settings.read_text(), "# existing settings\n")
                self.assertEqual(completion.read_bytes(), self.completion.read_bytes())
                self.assertTrue(autoload.is_symlink())
                self.assertEqual(autoload.resolve(), completion)
        self.assertFalse((self.home / "relative").exists())

    def test_install_adds_bash_path_once(self):
        rc = self.home / ".bashrc"
        rc.write_text("# existing settings without a final newline")
        env = self.env.copy()
        env.pop("PREFIX", None)
        bindir = self.home / ".local/bin"
        env["PATH"] = f"{bindir}-other:{env['PATH']}"
        for _ in range(2):
            subprocess.run([PACKAGE / "install.sh"], cwd=self.home, env=env,
                           check=True, capture_output=True)
        self.assertTrue(rc.read_text().startswith("# existing settings without a final newline\n"))
        self.assertEqual(rc.read_text().count("export PATH="), 1)
        result = subprocess.run(["bash", "-c", 'source ~/.bashrc; source ~/.bashrc; echo "$PATH"; command -v pub'],
                                cwd=self.home, env=env, check=True, text=True, capture_output=True)
        self.assertEqual(result.stdout.splitlines(), [f"{bindir}:{env['PATH']}", str(bindir / "pub")])

    def test_install_quotes_relative_custom_prefix_for_bash(self):
        prefix = "tools' $(echo wrong) *"
        subprocess.run([PACKAGE / "install.sh", "--prefix", prefix], cwd=self.home,
                       env=self.env, check=True, capture_output=True)
        result = subprocess.run(["bash", "-c", 'source ~/.bashrc; command -v pub'], cwd=self.root,
                                env=self.env, check=True, text=True, capture_output=True)
        self.assertEqual(result.stdout.strip(), str(self.home / prefix / "bin/pub"))

    def test_install_skips_bashrc_when_on_path_or_opted_out(self):
        prefix = self.home / "tools"
        env = {**self.env, "PREFIX": str(prefix), "PATH": f"{self.env['PATH']}:{prefix}/bin"}
        subprocess.run([PACKAGE / "install.sh"], env=env, check=True, capture_output=True)
        self.assertFalse((self.home / ".bashrc").exists())
        subprocess.run([PACKAGE / "install.sh", "--no-modify-path", "--prefix", prefix],
                       env=self.env, check=True, capture_output=True)
        self.assertFalse((self.home / ".bashrc").exists())
        self.assertTrue((prefix / "bin/pub").is_file())

    def test_commands_and_flags_outside_checkout(self):
        choices = self.complete("", cwd=self.home)
        for command in ("init", "load", "status", "review", "prompt", "audit-parent", "kys"):
            self.assertIn(command, choices)
        self.assertNotIn("__complete", choices)
        self.assertEqual(self.complete("lo"), ["load"])
        self.assertIn("-C", self.complete("-"))
        self.assertIn("--help", self.complete("load", "--"))
        self.assertIn("--help", self.complete("prompt", "--"))
        self.assertIn("--audit-parent", self.complete("init", "--"))
        self.assertIn("--continue", self.complete("review", "other", "only", "--"))
        self.assertIn("--clear", self.complete("kys", "--"))
        self.assertCountEqual(self.complete("audit-parent", ""), ["ls", "add", "set", "rm"])

    def test_names_are_read_directly_without_discovery_or_writes(self):
        # Walking the audit inventory would fail on this unrelated broken journal.
        journal = self.root / "nested/broken-pub.git/.git/pub/state.json"
        journal.parent.mkdir(parents=True)
        journal.write_text("{")
        before = set(self.home.rglob("*"))
        self.assertCountEqual(self.complete("review", ""), ["draft 笔记", "other"])
        self.assertEqual(self.complete("status", "draft "), ["draft 笔记"])
        self.assertCountEqual(self.complete("review", "draft 笔记", ""), ["full", "简版"])
        self.assertEqual(self.complete("status", "other", ""), ["only"])
        self.assertEqual(self.complete("status", "unknown", ""), [])
        self.assertEqual(set(self.home.rglob("*")), before)

    def test_review_options_are_distinct_from_literal_names(self):
        self.manifest.write_text(self.manifest.read_text().replace('"other"', '"--continue"'))
        self.assertEqual(self.complete("review", "--continue", "draft 笔记", "f"), ["full"])
        self.assertEqual(self.complete("review", "--", "--con"), ["--continue"])
        self.assertEqual(self.complete("review", "--", "--continue", ""), ["only"])
        self.assertEqual(self.complete("review", "--", "draft 笔记", "full", ""), [])
        self.assertEqual(self.complete("review", "--continue", "draft 笔记", "full", ""), [])

    def test_incomplete_or_missing_mapping_is_quiet(self):
        self.manifest.write_text("[[unfinished")
        self.assertEqual(self.complete("status", ""), [])
        self.manifest.unlink()
        self.assertEqual(self.complete("review", ""), [])
        self.assertEqual(self.complete("review", "", cwd=self.home), [])

    def test_audit_context_and_owned_clear_targets(self):
        shared = self.home / "shared audits"
        for args in (("init", "--audit-parent", shared), ("load",)):
            subprocess.run([self.pub, *args], cwd=self.root, env=self.env, capture_output=True, check=True)
        audit = shared / "notes.md-pub.git"
        self.assertEqual(self.complete("review", "dr", cwd=audit), ["draft 笔记"])
        self.assertEqual(self.complete("-C", audit, "status", "draft 笔记", "简", cwd=self.home), ["简版"])
        self.assertIn(str(shared), self.complete("audit-parent", "rm", ""))
        foreign = shared / "foreign-pub.git"
        marker = foreign / ".git/pub/state.json"
        marker.parent.mkdir(parents=True)
        marker.write_text('{"version":2,"original":"foreign","src":"/elsewhere/file","public_root":"/elsewhere"}')
        choices = self.complete("kys", "--clear", "")
        self.assertIn(str(shared), choices)
        self.assertIn(str(audit), choices)
        self.assertNotIn(str(foreign), choices)
        self.assertNotIn("all", choices)
        self.assertIn("all", self.complete("kys", "--clear", "a"))

        # Bare names work only when unique and unshadowed in the caller's directory.
        self.assertEqual(self.complete("kys", "--clear", "not"), [audit.name])
        (self.root / audit.name).touch()
        self.assertEqual(self.complete("kys", "--clear", "not"), [])
        (self.root / audit.name).unlink()
        shutil.copytree(audit, shared / "copy" / audit.name)
        self.assertEqual(self.complete("kys", "--clear", "not"), [])
        self.assertEqual(self.complete("kys", "--clear", "../shared audits/cop"),
                         ["../shared audits/copy/" + audit.name])

    def test_directory_arguments_use_effective_cwd_and_filter_out_files(self):
        (self.root / "sample dir").mkdir()
        (self.root / "sample file").touch()
        self.assertEqual(self.complete("-C", "pub", cwd=self.home), ["public checkout/"])
        for args in (("init", "--audit-parent", "."), ("audit-parent", "add"), ("audit-parent", "set")):
            self.assertEqual(self.complete("-C", self.root, *args, "sam", cwd=self.home), ["sample dir/"])

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("script") and shutil.which("bash"),
                         "Interactive test needs Bash and Linux script")
    def test_installed_bash_completion_keeps_arguments_literal(self):
        # Feed real TABs through Readline. Echo the final arguments instead of
        # dispatching the completed commands. The adapter invokes the installed CLI.
        with self.manifest.open("a") as manifest:
            manifest.write('[[file]]\nname="price$(printf wrong)"\nsrc="~/price"\n'
                           '[[file.edition]]\nname="full"\ndst="price"\n')
        env = {**self.env, "PATH": str(self.pub.parent) + os.pathsep + self.env["PATH"],
               "COMPLETION": str(self.completion), "HISTFILE": "/dev/null", "TERM": "dumb"}
        lines = ['source "$COMPLETION"', 'pub() { printf "<%s>" "$@"; echo; }',
                 'pub lo\t', 'pub re\tdr\tf\t--co\t', 'pub status "dr\t简\t',
                 'pub status pri\tf\t', 'pub status "pri\tf\t', 'exit']
        result = subprocess.run(["script", "-qec", "bash --noprofile --norc -i", "/dev/null"],
                                cwd=self.root, input="\n".join(lines) + "\n", env=env,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("<load>", result.stdout)
        self.assertIn("<review><draft 笔记><full><--continue>", result.stdout)
        self.assertIn("<status><draft 笔记><简版>", result.stdout)
        self.assertEqual(result.stdout.count("<status><price$(printf wrong)><full>"), 2, result.stdout)
