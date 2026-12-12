"""Exercise discovery, checkout configuration and selective teardown with the installed CLI."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "src"))
import pubcli
import pubmanage


class ManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        env = {**os.environ, "HOME": temp.name, "XDG_CONFIG_HOME": ""}
        subprocess.run([PACKAGE / "install.sh", "--prefix", temp.name], env=env, check=True, capture_output=True)
        cls.pub = Path(temp.name) / "bin/pub"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.scratch = Path(temp.name)
        self.root = self.repo("public")
        self.other = self.repo("other")
        self.shared = self.scratch / "shared audits"
        self.config = self.scratch / "xdg/pub/.pubconfig"
        self.env = {**os.environ, "HOME": str(self.scratch), "XDG_CONFIG_HOME": str(self.config.parents[1]),
                    "GIT_AUTHOR_NAME": "Author", "GIT_COMMITTER_NAME": "Author",
                    "GIT_AUTHOR_EMAIL": "author@example.invalid", "GIT_COMMITTER_EMAIL": "author@example.invalid"}

    def repo(self, name):
        path = self.scratch / name
        subprocess.run(["git", "init", "-q", str(path)], check=True)
        return path

    def call(self, *args, cwd=None, answer="", error=None):
        result = subprocess.run([self.pub, "-C", cwd or self.root, *args], cwd=self.scratch,
                                env=self.env, text=True, input=answer, capture_output=True, timeout=15)
        message = result.stdout + result.stderr
        if error is None:
            self.assertEqual(result.returncode, 0, message)
        else:
            self.assertNotEqual(result.returncode, 0, message)
            self.assertIn(error, message)
        return message

    def direct(self, *args):
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return pubcli.main(["-C", str(self.root), *args])

    def mapping(self, root, *names):
        blocks = []
        for name in names:
            src = self.scratch / (name + ".txt")
            src.write_text(name + " private\n")
            blocks.append(f'[[file]]\nname={json.dumps(name)}\nsrc={json.dumps(str(src))}\n'
                          f'    [[file.edition]]\n    name="full"\n    dst={json.dumps(name + ".out")}\n')
        (root / "publist.toml").write_text("\n".join(blocks))

    def start(self, name, root=None):
        msg = self.call("review", name, "full", cwd=root)
        return Path(next(line.removeprefix("Audit checkout: ") for line in msg.splitlines()
                         if line.startswith("Audit checkout: ")))

    def test_init_prompt_flags_template_and_preserve_hand_edits(self):
        self.call("init", cwd=self.scratch, error="not a git repository")
        self.call("audit-parent", "ls", error="pub init")
        sub = self.root / "one"
        sub.mkdir()
        ignore = self.root / ".gitignore"
        ignore.write_bytes(b"# keep\r\nold")
        self.assertIn("Audit parent:", self.call("init", cwd=sub, answer="\n"))
        self.assertEqual(ignore.read_bytes(), b"# keep\r\nold\r\n/publist.toml\r\n*.git\r\n")
        manifest = self.root / "publist.toml"
        initial = manifest.read_text()
        self.assertIn("\n    [[file.edition]]\n", initial)
        self.assertEqual(tomllib.loads(initial)["file"][0]["edition"][0]["name"], "default")
        manifest.write_text("# handwritten\n" + initial)
        self.assertNotIn("Audit parent:", self.call("init", "--audit-parent", ".", cwd=self.root))
        self.assertEqual(manifest.read_text(), "# handwritten\n" + initial)
        self.assertEqual(self.call("audit-parent", "ls", cwd=sub).strip(), str(self.root))
        self.assertEqual(ignore.read_bytes().count(b"*.git"), 1)

    def test_init_appends_effective_rules_and_refuses_indexed_mapping(self):
        ignore = self.root / ".gitignore"
        ignore.write_text("/publist.toml\n*.git\n!publist.toml\n!*.git\n")
        self.call("init", "--audit-parent", ".")
        self.assertTrue(ignore.read_text().endswith("!*.git\n/publist.toml\n*.git\n"))
        subprocess.run(["git", "-C", self.root, "add", "-f", "publist.toml"], check=True)
        self.call("init", "--audit-parent", ".", error="index tracks")
        self.call("kys", error="index tracks")
        self.assertTrue((self.root / "publist.toml").exists())

    def test_load_creates_one_empty_audit_per_original_even_when_offline(self):
        self.call("init", "--audit-parent", str(self.shared))
        self.mapping(self.root, "notes", "offline")
        (self.scratch / "offline.txt").unlink()
        with (self.root / "publist.toml").open("a") as manifest:
            manifest.write('[[file.edition]]\nname="short"\ndst="articles/short.txt"\n')
        self.call("load")
        audits = {self.shared / f"{name}.txt-pub.git" for name in ("notes", "offline")}
        self.assertEqual(set(self.shared.rglob("*-pub.git")), audits)
        for audit in audits:
            state = json.loads((audit / ".git/pub/state.json").read_bytes())
            self.assertIsNone(state["source_head"])
            self.assertIsNone(state["pending"])
            self.assertEqual(state["history"], [])
            self.assertFalse((audit / "content").exists())
            for command in ("ls-files", "for-each-ref"):
                self.assertEqual(subprocess.check_output(["git", "-C", audit, command]), b"")
        self.assertFalse((self.root / "articles").exists())
        self.assertFalse(list(self.root.glob("*.out")))
        self.assertEqual(self.call("status").count("UNPUBLISHED"), 3)

        # The first review can target any edition, even on an empty audit.
        (self.scratch / "offline.txt").write_text("now available")
        self.call("review", "offline", "short")
        self.call("review", "offline", "short", "--continue")
        self.assertEqual((self.root / "articles/short.txt").read_text(), "now available")

    def test_reload_from_audit_picks_up_new_original_and_preserves_review(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "notes")
        self.call("load")
        audit = self.start("notes")
        (audit / "content").write_text("hand edit")
        files = [audit / path for path in ("content", ".git/index", ".git/pub/state.json")]
        before = [path.read_bytes() for path in files]
        self.mapping(self.root, "notes", "added")
        self.call("load", cwd=audit)
        self.call("load")
        self.assertTrue((self.root / "added.txt-pub.git/.git/pub/state.json").is_file())
        self.assertEqual([path.read_bytes() for path in files], before)
        self.assertIn("REVIEWING", self.call("status", "notes", "full"))

    def test_load_checks_occupied_audit_paths_before_creating_any(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "one", "two")
        occupied = self.root / "two.txt-pub.git"
        occupied.mkdir()
        self.call("load", error="not a pub audit repository")
        self.assertFalse((self.root / "one.txt-pub.git").exists())
        self.assertEqual(list(occupied.iterdir()), [])

    def test_global_per_checkout_settings_nested_normalization_and_fallback(self):
        sibling = self.scratch / "another parent"
        self.call("init", answer=str(self.shared) + "\n" + str(sibling) + "\n\n")
        self.call("init", "--audit-parent", ".", cwd=self.other)
        self.assertEqual(self.call("audit-parent", "ls").splitlines(), list(map(str, (self.shared, sibling))))
        self.assertEqual(self.call("audit-parent", "ls", cwd=self.other).strip(), str(self.other))
        self.assertIn("nested", self.call("audit-parent", "add", str(self.shared / "inner")))
        self.assertIn("nested", self.call("audit-parent", "set", str(sibling / "sub"), str(sibling)))
        self.assertEqual(self.call("audit-parent", "ls").splitlines(), [str(sibling)])
        self.call("audit-parent", "add", str(self.shared), cwd=self.other)
        self.call("audit-parent", "rm", str(sibling))
        self.assertEqual(self.call("audit-parent", "ls").strip(), str(self.root))
        entries = tomllib.loads(self.config.read_text())["checkout"]
        self.assertEqual([entry["root"] for entry in entries], [str(self.other)])
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.call("audit-parent", "rm", str(self.shared), error="Unregistered")

    def test_discovery_after_move_resumes_pending_review_with_original_offline(self):
        self.call("init", "--audit-parent", ".", str(self.shared))
        self.mapping(self.root, "notes")
        audit = self.start("notes")
        (audit / "content").write_text("hand edit")
        (self.scratch / "notes.txt").unlink()
        moved = self.shared / "under" / "another" / audit.name
        moved.parent.mkdir(parents=True)
        audit.rename(moved)
        self.assertIn(str(moved), self.call("review", "notes", "full", cwd=moved))
        self.assertEqual((moved / "content").read_text(), "hand edit")
        self.assertFalse(audit.exists())
        subprocess.run(["git", "-C", moved, "add", "content"], check=True)
        self.call("review", "notes", "full", "--continue", cwd=moved)
        self.assertEqual((self.root / "notes.out").read_text(), "hand edit")
        self.assertIn("IDLE", self.call("status"))

    def test_duplicate_discovery_and_symlinks_never_create_or_clear_the_wrong_repo(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "notes")
        audit = self.start("notes")
        duplicate = self.root / "nested" / audit.name
        shutil.copytree(audit, duplicate)
        self.call("status", error="Ambiguous audit")
        shutil.rmtree(duplicate)
        duplicate.symlink_to(audit, target_is_directory=True)
        self.assertIn("REVIEWING", self.call("status"))
        self.call("kys", "--clear", str(duplicate), error="symlink")
        self.assertTrue(audit.exists())
        self.assertTrue((self.root / "publist.toml").exists())
        self.call("audit-parent", "set", str(duplicate), error="symlink")

    def test_discovery_prunes_linked_and_nested_worktrees_and_rejects_invalid_state(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "notes")
        nested = self.repo("public/nested")
        (self.root / "linked").symlink_to(self.other, target_is_directory=True)
        for other in (nested, self.other):
            journal = other / "invalid-pub.git/.git/pub/state.json"
            journal.parent.mkdir(parents=True)
            journal.write_text("[]")
        self.call("load")
        self.assertIn("UNPUBLISHED", self.call("status"))
        journal = self.root / "notes.txt-pub.git/.git/pub/state.json"
        journal.write_text("[]")
        self.call("kys", "--clear", "all", error="Invalid pub audit state")
        self.assertTrue(journal.is_file())
        self.assertTrue((self.root / "publist.toml").is_file())

    def test_default_teardown_preserves_audits_outputs_and_other_checkout_settings(self):
        for root in (self.root, self.other):
            self.call("init", "--audit-parent", str(self.shared), cwd=root)
            self.mapping(root, "notes")
        one = self.start("notes")
        two = self.start("notes", self.other)
        self.assertNotEqual(one, two)
        self.call("review", "notes", "full", "--continue")
        self.call("kys")
        self.assertTrue(one.is_dir())
        self.assertTrue(two.is_dir())
        self.assertTrue((self.root / "notes.out").is_file())
        self.assertFalse((self.root / "publist.toml").exists())
        self.assertIn("*.git", (self.root / ".gitignore").read_text())
        self.assertEqual([x["root"] for x in tomllib.loads(self.config.read_text())["checkout"]], [str(self.other)])
        self.call("kys")
        self.assertIn("REVIEWING", self.call("status", cwd=self.other))
        self.call("init", "--audit-parent", str(self.shared))
        self.mapping(self.root, "notes")
        self.assertIn("IDLE", self.call("status"))

    def test_clear_single_parent_and_all_leave_unrelated_files_and_foreign_audits(self):
        second = self.scratch / "second"
        for root in (self.root, self.other):
            self.call("init", "--audit-parent", str(self.shared), "--audit-parent", str(second), cwd=root)
        self.mapping(self.root, "one", "two", "three")
        self.mapping(self.other, "foreign")
        one, two, three = (self.start(n) for n in ("one", "two", "three"))
        foreign = self.start("foreign", self.other)
        moved = second / two.name
        two.rename(moved)
        sentinel = self.shared / "keep.txt"
        sentinel.write_text("unrelated")
        unrelated = self.shared / "unrelated-pub.git"
        subprocess.run(["git", "init", "-q", unrelated], check=True)
        self.call("kys", "--clear", str(foreign), error="owned audit")
        self.call("kys", "--clear", str(unrelated), error="owned audit")
        self.call("kys", "--clear", one.name)
        self.assertFalse(one.exists())
        self.assertTrue(three.exists())
        self.call("init", "--audit-parent", str(self.shared), "--audit-parent", str(second))
        self.call("kys", "--clear", str(second))
        self.assertFalse(moved.exists())
        self.assertTrue(second.is_dir())
        self.call("init", "--audit-parent", str(self.shared), "--audit-parent", str(second))
        self.call("kys", "--clear", "all")
        self.assertFalse(three.exists())
        self.assertTrue(foreign.is_dir())
        self.assertTrue(unrelated.is_dir())
        self.assertEqual(sentinel.read_text(), "unrelated")

    def test_external_parent_in_another_git_checkout_must_ignore_private_audit(self):
        self.call("init", "--audit-parent", str(self.other))
        self.mapping(self.root, "notes")
        self.call("review", "notes", "full", error="ignore rule")
        self.assertFalse((self.other / "notes.txt-pub.git").exists())
        (self.other / ".gitignore").write_text("*.git\n")
        path = self.start("notes")
        self.assertEqual(path.parent, self.other)
        self.assertIn("REVIEWING", self.call("status", cwd=path))

    def test_legacy_migration_and_relocation_keep_index_state_and_mapping_comments(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "notes")
        audit = self.start("notes")
        state_file = audit / ".git/pub/state.json"
        state = json.loads(state_file.read_bytes())
        del state["public_root"]
        state_file.write_text(json.dumps(state))
        raw = state_file.read_bytes()
        legacy = self.root / "publish.toml"
        current = self.root / "publist.toml"
        legacy.write_text("# private comment\n" + current.read_text().replace("    [[file.edition]]",
                            'audit_parent = "old/place"\n[[file.edition]]'))
        current.unlink()
        (self.root / ".gitignore").write_text("/publish.toml\n*.git\n")
        under = self.root / "old/place" / audit.name
        under.parent.mkdir(parents=True)
        audit.rename(under)
        old_index = (under / ".git/index").read_bytes()
        self.call("init", "--audit-parent", ".", str(self.shared))
        self.assertFalse(legacy.exists())
        self.assertIn("# private comment", current.read_text())
        self.assertNotIn("audit_parent =", current.read_text())
        self.assertIn("\n    [[file.edition]]\n", current.read_text())
        under.rename(self.shared / audit.name)
        moved = self.shared / audit.name
        self.assertEqual((moved / ".git/index").read_bytes(), old_index)
        self.assertEqual((moved / ".git/pub/state.json").read_bytes(), raw)
        self.assertIn(str(moved), self.call("status", "notes", "full", cwd=moved))

    def test_interrupted_selective_clear_retries_exact_owned_directory(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "one", "two")
        one, two = self.start("one"), self.start("two")
        with patch.object(pubmanage.shutil, "rmtree", side_effect=OSError("power cut after rename")):
            self.assertEqual(self.direct("kys", "--clear", str(one)), 1)
        self.assertTrue(two.exists())
        self.assertFalse(one.exists())
        self.assertTrue((self.root / "publist.toml").is_file())
        self.call("status", error="pub kys transaction is pending")
        self.call("kys", "--clear", "all", error="same --clear")
        self.call("kys", "--clear", str(one))
        self.assertTrue(two.exists())
        self.assertFalse(list(self.root.glob(".pub-clear-*.git")))

    def test_concurrent_writes_for_two_public_checkouts_keep_both_settings(self):
        from concurrent.futures import ThreadPoolExecutor
        self.call("init", "--audit-parent", ".")
        self.call("init", "--audit-parent", ".", cwd=self.other)
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(self.call, "audit-parent", "set", str(self.shared), cwd=self.root)
            b = pool.submit(self.call, "audit-parent", "set", str(self.shared), cwd=self.other)
            a.result()
            b.result()
        self.assertEqual(self.call("audit-parent", "ls").strip(), str(self.shared))
        self.assertEqual(self.call("audit-parent", "ls", cwd=self.other).strip(), str(self.shared))
        self.assertEqual(len(tomllib.loads(self.config.read_text())["checkout"]), 2)

    def test_interrupted_migration_retains_edits_and_can_resume(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "notes")
        original = self.root / "publish.toml"
        current = self.root / "publist.toml"
        current.rename(original)
        with (self.root / ".gitignore").open("a") as h:
            h.write("/publish.toml\n")
        with patch.object(pubmanage, "install_parents", side_effect=OSError("interrupted after new mapping")):
            self.assertEqual(self.direct("init", "--audit-parent", "."), 1)
        initial = current.read_bytes()
        current.write_text("# independent edit\n")
        self.call("init", "--audit-parent", ".", error="changed during migration")
        self.assertEqual(current.read_text(), "# independent edit\n")
        self.assertTrue(original.is_file())
        current.write_bytes(initial)
        self.call("init", "--audit-parent", ".")
        self.assertFalse(original.exists())
        self.assertFalse((self.root / ".git/pub-init-v1").exists())
        self.assertIn("notes", self.call("status"))

    def test_migration_rechecks_new_file_before_deleting_old_one(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "notes")
        old = self.root / "publish.toml"
        current = self.root / "publist.toml"
        current.rename(old)
        original = old.read_bytes()
        with (self.root / ".gitignore").open("a") as f:
            f.write("/publish.toml\n")

        def edit_during_init(root, parents):
            current.write_text("# author edit\n")

        with patch.object(pubmanage, "install_parents", side_effect=edit_during_init):
            self.assertEqual(self.direct("init", "--audit-parent", "."), 1)
        self.assertEqual(old.read_bytes(), original)
        self.assertEqual(current.read_text(), "# author edit\n")
        self.call("status", error="Retry pub init")
        current.write_bytes(original)
        self.call("init", "--audit-parent", ".")
        self.assertFalse(old.exists())
        self.assertIn("notes", self.call("status"))

    def test_different_originals_with_same_basename_can_use_one_parent(self):
        self.call("init", "--audit-parent", str(self.shared))
        blocks = []
        for name in ("one", "two"):
            src = self.scratch / name / "data.json"
            src.parent.mkdir()
            src.write_text(name)
            blocks.append(f'[[file]]\nname="{name}"\nsrc={json.dumps(str(src))}\n'
                          f'    [[file.edition]]\n    name="full"\n    dst="{name}.out"')
        (self.root / "publist.toml").write_text("\n".join(blocks))
        # Start in reverse manifest order. Both pending reviews must stay addressable.
        two, one = self.start("two"), self.start("one")
        self.assertNotEqual(one, two)
        self.assertEqual(one.name, two.name)
        self.assertEqual((one / "content").read_text(), "one")
        self.assertEqual((two / "content").read_text(), "two")
        self.call("kys", "--clear", one.name, error="Ambiguous audit name")
        self.assertTrue((self.root / "publist.toml").exists())
        self.assertIn(str(two), self.call("status", "two", "full"))

    def test_unrelated_tracked_publish_toml_survives_init_and_teardown(self):
        old = self.root / "publish.toml"
        original = '[[file]]\nsrc="input"\n[[file.edition]]\nname="other"\n'
        old.write_text(original)
        subprocess.run(["git", "-C", self.root, "add", "publish.toml"], check=True)
        self.call("init", "--audit-parent", ".")
        self.assertIn("Replace this example", (self.root / "publist.toml").read_text())
        self.call("kys")
        self.assertEqual(old.read_text(), original)

    def test_one_init_option_accepts_space_separated_paths(self):
        other = self.scratch / "another dir"
        listed = [str(self.root), str(self.shared), str(other)]
        msg = self.call("init", "--audit-parent", ".", str(self.shared), str(other))
        self.assertNotIn("Audit parent:", msg)
        self.assertEqual(self.call("audit-parent", "ls").splitlines(), listed)
        self.call("init", "--audit-parent", error="expected at least one argument")
        self.call("init", "--audit-parent=", ".", str(self.shared), error="unrecognized arguments")
        self.assertEqual(self.call("audit-parent", "ls").splitlines(), listed)
        self.assertIn("nested", self.call("init", "--audit-parent", ".", "inside", str(self.shared)))
        self.assertEqual(self.call("audit-parent", "ls").splitlines(), listed[:2])

    def test_status_shares_git_checks_across_editions(self):
        self.call("init", "--audit-parent", ".")

        def count_calls(edition_count):
            rows = []
            for name in ("one", "two", "three"):
                rows.append(f'[[file]]\nname="{name}"\nsrc="../{name}.md"')
                for i in range(edition_count):
                    rows.append(f'[[file.edition]]\nname="e{i}"\ndst="docs/{name}/e{i}.md"')
            (self.root / "publist.toml").write_text("\n".join(rows))
            self.call("load")
            with patch.object(subprocess, "run", wraps=subprocess.run) as run:
                self.assertEqual(self.direct("status"), 0)
            return [call.args[0] for call in run.call_args_list if call.args[0][0] == "git"]

        single = count_calls(1)
        many = count_calls(12)
        # Extra editions require at most one ref-format check per new label.
        self.assertLessEqual(len(many), len(single) + 11)
        self.assertEqual(self.call("status").count("UNPUBLISHED"), 36)

    def test_bulk_preflight_checks_every_audit_and_destination(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "one", "last file")
        with (self.root / ".gitignore").open("a") as ignore:
            ignore.write("!last file.txt-pub.git/\n")
        self.call("load", error="ignore rule for last file.txt-pub.git")
        self.assertFalse((self.root / "one.txt-pub.git").exists())
        (self.root / ".gitignore").write_text("/publist.toml\n*.git\n")
        with (self.root / "publist.toml").open("a") as manifest:
            manifest.write('[[file.edition]]\nname="late"\ndst="docs/sub/result"\n')
        (self.root / "docs").mkdir()
        (self.root / "docs/sub").symlink_to(self.other)
        self.call("load", error="symlink")
        self.assertFalse((self.root / "one.txt-pub.git").exists())

    def test_unknown_journal_phase_cannot_approve_or_deliver(self):
        self.call("init", "--audit-parent", ".")
        self.mapping(self.root, "notes")
        audit = self.start("notes")
        journal = audit / ".git/pub/state.json"
        state = json.loads(journal.read_bytes())
        state["pending"]["phase"] = "UNKNOWN"
        journal.write_text(json.dumps(state))
        self.call("review", "notes", "full", "--continue", error="Invalid pending transaction")
        self.assertFalse((self.root / "notes.out").exists())
        self.assertEqual(json.loads(journal.read_bytes()), state)
