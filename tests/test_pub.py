"""Exercise the installed CLI with real Git repositories and interrupted transactions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "src"))

import pubcli
import pubdelivery
import pubreview


def run(*args, cwd, env, ok=True):
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)
    if ok and result.returncode:
        raise AssertionError(result.stderr.decode(errors="replace"))
    return result


class PublicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.install = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.install.cleanup)
        prefix = Path(cls.install.name) / "tool prefix"
        env = {**os.environ, "HOME": cls.install.name, "XDG_CONFIG_HOME": ""}
        for _ in range(2):
            run(PACKAGE / "install.sh", "--prefix", prefix, cwd=cls.install.name, env=env)
        cls.command = prefix / "bin/pub"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.root = self.tmp / "public"
        self.source = self.tmp / "private input"
        self.source.write_bytes(b"private-marker\none\nmiddle\nlast\n")
        self.rel = "docs/public file"
        self.dest = self.root / self.rel
        self.audit = self.root / (self.source.name + "-pub.git")
        self.work = self.audit / "content"
        self.env = {**os.environ, "HOME": str(self.tmp), "XDG_CONFIG_HOME": str(self.tmp / "config"),
                    "GIT_AUTHOR_NAME": "Author", "GIT_AUTHOR_EMAIL": "a@example.invalid",
                    "GIT_COMMITTER_NAME": "Author", "GIT_COMMITTER_EMAIL": "a@example.invalid"}
        self.enterContext(patch.dict(os.environ, {"XDG_CONFIG_HOME": self.env["XDG_CONFIG_HOME"]}))
        self.git("init", "-q", "-b", "main", str(self.root), cwd=self.tmp)
        self.ignore = self.root / ".gitignore"
        self.ignore.write_text("/publist.toml\n*.git\n")
        self.git("add", ".gitignore", cwd=self.root)
        self.git("commit", "-qm", "Initial public repository", cwd=self.root)
        self.manifest = self.root / "publist.toml"
        self.mapping()

    def mapping(self, editions=None, audit_parent=None):
        spec = f'[[file]]\nname = "article"\nsrc = {json.dumps(str(self.source))}\n'

        for name, dest in (editions or {"default": self.rel}).items():
            spec += f'[[file.edition]]\nname = {json.dumps(name)}\ndst = {json.dumps(dest)}\n'
        self.manifest.write_text(spec)
        if audit_parent is not None:
            self.cli("audit-parent", "set", audit_parent)

    def git(self, *args, cwd=None, ok=True):
        return run("git", *args, cwd=cwd or self.audit, env=self.env, ok=ok).stdout

    def cli(self, *args, error=None, cwd=None):
        result = run(self.command, "-C", cwd or self.root, *args, cwd=self.tmp, env=self.env, ok=False)
        message = (result.stdout + result.stderr).decode(errors="replace")
        if error is None:
            self.assertEqual(result.returncode, 0, message)
        else:
            self.assertNotEqual(result.returncode, 0, message)
            self.assertIn(error, message)
        return message

    def start(self, edition="default", **kwargs):
        return self.cli("review", "article", edition, **kwargs)

    def approve(self, edition="default", **kwargs):
        return self.cli("review", "article", edition, "--continue", **kwargs)

    @property
    def state(self):
        return json.loads((self.audit / ".git/pub/state.json").read_bytes())

    def successful_first(self):
        self.assertIn("REVIEWING", self.start())
        self.assertFalse(self.dest.exists())
        self.work.write_bytes(self.work.read_bytes().replace(b"private-marker", b"redacted"))
        self.git("add", "--", self.work.name)
        self.approve()
        return self.state["history"][-1]["approved"]

    def test_exact_bytes_separate_history_and_no_private_public_objects(self):
        binary_text = b"private-marker\r\n\xffcontent without newline"
        public = b"edited\r\n\xffcontent without newline"
        self.source.write_bytes(binary_text)
        self.env["GIT_DIR"] = str(self.root / ".git")
        self.env["GIT_INDEX_FILE"] = str(self.root / ".git/index")
        self.start()
        self.env.pop("GIT_DIR")
        self.env.pop("GIT_INDEX_FILE")
        self.assertEqual(self.git("show", "dev:" + self.work.name), binary_text)
        self.assertEqual(self.work.read_bytes(), binary_text)
        self.assertEqual(self.git("show", ":" + self.work.name), binary_text)
        self.work.write_bytes(public)
        self.approve(error="Unstaged")
        self.git("add", "--", self.work.name)
        self.approve(cwd=self.audit)
        self.assertEqual(self.dest.read_bytes(), public)
        self.assertEqual(self.git("rev-list", "--count", "rls/default").strip(), b"1")
        self.assertEqual(self.git("merge-base", "rls/default", "dev", ok=False), b"")
        self.assertEqual(self.git("rev-list", "--count", "--all", cwd=self.root).strip(), b"1")
        objects = self.git("cat-file", "--batch-all-objects", "--batch", cwd=self.root)
        self.assertNotIn(b"private-marker", objects)
        self.assertNotIn(os.fsencode(self.source), objects)
        self.assertEqual(self.git("diff", "--cached", cwd=self.root), b"")
        self.assertIn("Already delivered", self.approve())

    def test_one_time_import_overlap_prompt_and_empty_commit(self):
        first = self.successful_first()
        self.source.write_bytes(b"new-private\none\nmiddle\nlast\n")
        self.assertIn("Resolve and stage", self.start())
        self.assertIn(b"new-private", self.work.read_bytes())
        self.assertTrue(self.git("ls-files", "-u"))
        self.assertEqual(self.cli("prompt", cwd=self.audit), "(rls/default|REVIEWING)")
        self.approve(error="conflicted")
        self.git("restore", "--source=HEAD", "--staged", "--worktree", "--", self.work.name)
        self.source.write_bytes(b"later private change")
        self.start()
        self.assertEqual(self.work.read_bytes(), self.dest.read_bytes())
        self.approve(error="Already approved")
        self.git("commit", "--allow-empty", "-qm", "Reviewed and discarded every hunk")
        head = self.git("rev-parse", "HEAD").decode().strip()
        self.approve()
        self.assertNotEqual(first, head)
        self.assertEqual(self.state["history"][-1]["approved"], head)
        self.assertEqual(self.git("show", "dev:" + self.work.name), b"new-private\none\nmiddle\nlast\n")
        self.assertEqual(self.cli("prompt", cwd=self.audit), "")

    def test_windows_unicode_text_diff_merge_and_exact_export(self):
        import codecs
        def encoded(text):
            return codecs.BOM_UTF16_LE + text.encode("utf-16-le")
        initial = "sensitive\r\none\r\ntwo\r\nend\r\n"
        self.source.write_bytes(encoded(initial))
        self.start()
        self.assertIn(b"+sensitive", self.git("diff", "--cached"))
        self.work.write_bytes(encoded(initial.replace("sensitive", "reviewed")))
        self.git("add", ".")
        self.approve()
        self.source.write_bytes(encoded(initial + "another\r\n"))
        self.start()
        self.assertIn(b"+another", self.git("diff", "--cached"))
        self.approve()
        self.assertEqual(self.dest.read_bytes(), encoded(initial.replace("sensitive", "reviewed") + "another\r\n"))

    def test_unlogged_ancestor_and_divergence_keep_branch_and_use_delivered_baseline(self):
        self.start()
        self.work.write_bytes(b"old release\none\nmiddle\nlast\n")
        self.git("add", ".")
        self.git("commit", "-qm", "First audit draft")
        ancestor = self.git("rev-parse", "HEAD").decode().strip()
        self.work.write_bytes(b"redacted\none\nmiddle\nlast\n")
        self.git("commit", "-qam", "Final author choice")
        self.approve()
        self.source.write_bytes(self.source.read_bytes() + b"extra\n")
        self.start()
        self.git("restore", "--source=HEAD", "--staged", "--worktree", ".")
        self.git("switch", "-q", "--detach", ancestor)
        self.approve()
        self.assertEqual(self.dest.read_bytes(), b"old release\none\nmiddle\nlast\n")
        self.assertEqual(self.state["history"][-1]["approved"], ancestor)
        self.source.write_bytes(self.source.read_bytes() + b"next\n")
        self.start()
        self.assertNotIn(b"private-marker", self.work.read_bytes())
        self.assertEqual(self.state["pending"]["base"], self.state["history"][-1]["source"])
        self.git("restore", "--source=HEAD", "--staged", "--worktree", ".")
        self.git("switch", "-q", "--orphan", "different")
        self.work.write_bytes(b"divergent\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Independent history")
        divergent = self.git("rev-parse", "HEAD").decode().strip()
        self.approve()
        self.assertEqual(self.dest.read_bytes(), b"divergent\n")
        self.assertEqual(self.state["history"][-1]["approved"], divergent)
        original_tip = self.git("rev-parse", "rls/default")
        self.assertIn("tip is preserved", self.start())
        self.assertEqual(self.work.read_bytes(), b"divergent\n")
        self.assertEqual(self.git("rev-parse", "rls/default"), original_tip)
        self.git("commit", "--allow-empty", "-qm", "Reviewed on detached HEAD")
        self.approve()
        self.git("branch", "-D", "different", "rls/default")
        self.git("reflog", "expire", "--expire=now", "--all")
        self.git("gc", "--prune=now")
        self.assertEqual(self.git("rev-parse", divergent + "^{commit}").decode().strip(), divergent)
        self.assertTrue(self.git("rev-parse", self.state["history"][0]["source"] + "^{commit}"))

    def test_public_edit_and_absence_pause_export_then_retry_pinned_commit(self):
        self.dest.parent.mkdir()
        self.dest.write_bytes(b"original public\n")
        self.start()
        self.work.write_bytes(b"approved bytes\n")
        self.git("add", ".")
        self.dest.write_bytes(b"independent edit\n")
        self.assertIn("+independent edit", self.approve(error="Export paused"))
        pinned = self.state["pending"]["approved"]
        self.assertEqual(self.dest.read_bytes(), b"independent edit\n")
        self.git("commit", "--allow-empty", "-qm", "A newer HEAD")
        self.dest.unlink()
        self.approve(error="Export paused")
        self.assertFalse(self.dest.exists())
        self.dest.write_bytes(b"original public\n")
        self.source.unlink()
        self.work.write_text("Unstaged edits made after approval")
        self.approve()
        self.assertEqual(self.work.read_text(), "Unstaged edits made after approval")
        self.assertEqual(self.dest.read_bytes(), b"approved bytes\n")
        self.assertEqual(self.state["history"][-1]["approved"], pinned)
        self.assertEqual(len(self.state["history"]), 1)

    def test_destination_created_mid_review_and_already_delivered(self):
        self.start()
        self.dest.write_text("someone created this")
        self.approve(error="Export paused")
        target = self.work.read_bytes()
        self.dest.write_bytes(target)
        stamp = self.dest.stat().st_mtime_ns
        self.approve()
        self.assertEqual(self.dest.stat().st_mtime_ns, stamp)
        self.assertEqual(self.dest.read_bytes(), target)

    def test_symlink_replacing_public_file_preserves_target_and_approval(self):
        self.start()
        elsewhere = self.tmp / "other file"
        elsewhere.write_bytes(b"intervening contents")
        self.dest.symlink_to(elsewhere)
        self.approve(error="Export paused")
        approved = self.state["pending"]["approved"]
        self.assertTrue(self.dest.is_symlink())
        self.assertEqual(elsewhere.read_bytes(), b"intervening contents")
        self.dest.unlink()
        self.approve()
        self.assertEqual(self.state["history"][-1]["approved"], approved)

    def test_concurrent_command_cannot_approve_twice(self):
        from pubaudit import locked
        from pubmanifest import mappings
        self.start()
        with locked(mappings(self.root)["article", "default"]):
            self.approve(error="Another pub command")
        self.assertFalse(self.dest.exists())
        self.approve()
        self.assertEqual(len(self.state["history"]), 1)

    def test_overlapping_destinations_and_path_escape(self):
        original = self.manifest.read_text()
        for destination, message in (("../outside", "relative destination"),
                                     (self.rel, "Overlapping"), (self.audit.name + "/object", "Overlapping")):
            with self.subTest(destination=destination):
                self.manifest.write_text(original + f'\n[[file]]\nname="other"\nsrc="/offline"\n'
                                         f'[[file.edition]]\nname="other"\ndst={json.dumps(destination)}\n')
                self.start(error=message)
                self.assertFalse(self.audit.exists())

    def test_regular_file_required_and_binary_inputs(self):
        self.source.write_bytes(b"x\0z")
        self.start(error="NUL")
        self.assertIsNone(self.state["pending"])
        self.source.write_bytes(b"some text")
        self.start()
        self.work.unlink()
        self.git("add", "-u")
        self.approve(error="Restore the mapped regular file")
        self.work.symlink_to(self.source)
        self.git("add", ".")
        self.approve(error="Restore the mapped regular file")
        self.work.unlink()
        self.work.write_bytes(b"okay")
        self.git("add", ".")
        self.git("commit", "-qm", "Reviewed manually")
        self.git("rm", "-q", "--", self.work.name)
        self.git("commit", "-qm", "Removed mapped file")
        self.approve(error="Restore the mapped regular file")
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.state["history"])

    def test_real_git_operation_and_prompt(self):
        self.successful_first()
        self.start()
        self.git("switch", "-qc", "other")
        self.work.write_bytes(b"other side\n")
        self.git("commit", "-qam", "Other")
        self.git("switch", "-q", "rls/default")
        self.work.write_bytes(b"this side\n")
        self.git("commit", "-qam", "This side")
        self.git("merge", "other", ok=False)
        self.assertEqual(self.cli("prompt", cwd=self.audit), "(rls/default|REVIEWING|MERGING)")
        self.approve(error="MERGING")
        self.git("merge", "--abort")
        self.approve()
        self.assertEqual(self.dest.read_bytes(), b"this side\n")

    def test_effective_ignore_index_and_alias_checks_precede_import(self):
        self.ignore.write_text("*.git\n")
        self.start(error="ignore rule for publist.toml")
        self.ignore.write_text("/publist.toml\n")
        self.start(error="ignore rule for private input-pub.git")
        self.ignore.write_text("/publist.toml\n*.git\n")
        self.git("add", "-f", "publist.toml", cwd=self.root)
        self.start(error="index tracks publist.toml")
        self.git("rm", "--cached", "-q", "publist.toml", cwd=self.root)
        self.audit.mkdir(parents=True)
        (self.audit / "tracked").write_text("already indexed")
        self.git("add", "-f", self.audit.name + "/tracked", cwd=self.root)
        self.start(error="index tracks")
        self.assertFalse((self.audit / ".git").exists())
        self.git("rm", "--cached", "-q", self.audit.name + "/tracked", cwd=self.root)
        (self.audit / "tracked").unlink()
        self.start(error="not a pub audit repository")
        self.audit.rmdir()
        self.dest.parent.mkdir()
        self.dest.symlink_to(self.source)
        self.start(error="share an inode")
        self.dest.unlink()
        self.dest.parent.rmdir()
        self.dest.parent.symlink_to(self.tmp)
        self.start(error="symlink")

    def test_gitlink_at_destination_ancestor(self):
        head = self.git("rev-parse", "HEAD", cwd=self.root).decode().strip()
        self.git("update-index", "--add", "--cacheinfo", "160000," + head + ",docs", cwd=self.root)
        self.start(error="Git link at docs")
        self.assertFalse(self.audit.exists())

    def direct(self, *args):
        # In-process calls let the tests cut power at exact boundaries without
        # exposing an environment-controlled crash switch in the installed CLI.
        import contextlib
        import io
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return pubcli.main(["-C", str(self.root), "review", "article", "default", *args])

    def test_interrupted_handoff_never_reinjects_author_edits(self):
        original = pubreview.save

        def interrupt(mapping, state):
            if state["pending"]["phase"] == "REVIEWING":
                raise OSError("interrupted after handing off the index")
            original(mapping, state)

        with patch.object(pubreview, "save", interrupt):
            self.assertEqual(self.direct(), 1)
        captured = self.state["pending"]["source"]
        self.source.write_bytes(b"later source\n")
        self.work.write_bytes(b"author edits while recovering\n")
        self.git("add", ".")
        self.start()
        self.assertEqual(self.state["pending"]["source"], captured)
        self.assertEqual(self.git("show", ":" + self.work.name), b"author edits while recovering\n")
        self.approve()
        self.assertEqual(self.dest.read_bytes(), self.work.read_bytes())

    def test_interrupted_approval_uses_pinned_commit_once(self):
        self.start()
        original = pubreview.save

        def interrupt(mapping, state):
            if state["pending"]["phase"] == "DELIVERING":
                raise OSError("power cut after the ref transaction")
            original(mapping, state)

        with patch.object(pubreview, "save", interrupt):
            self.assertEqual(self.direct("--continue"), 1)
        pending = self.state["pending"]
        self.assertEqual(pending["phase"], "APPROVING")
        self.git("commit", "--allow-empty", "-qm", "Unrelated later work")
        self.approve()
        self.assertEqual(self.state["history"][0]["approved"], pending["approved"])
        self.assertEqual(self.git("rev-list", "--count", "HEAD").strip(), b"2")

    def test_interrupted_export_before_and_after_atomic_replacement(self):
        self.successful_first()
        for timing in ("before", "after"):
            with self.subTest(timing=timing):
                self.source.write_bytes(self.source.read_bytes() + timing.encode() + b"\n")
                self.start()
                expected = self.work.read_bytes()
                old = pubdelivery.exchange

                def interrupt(left, right):
                    if timing == "after":
                        old(left, right)
                    raise OSError("simulated loss of power")

                with patch.object(pubdelivery, "exchange", interrupt):
                    self.assertEqual(self.direct("--continue"), 1)
                approved = self.state["pending"]["approved"]
                self.approve()
                self.assertEqual(self.dest.read_bytes(), expected)
                self.assertEqual(self.state["history"][-1]["approved"], approved)

    def test_last_instant_public_edit_survives_atomic_exchange(self):
        self.successful_first()
        initial = self.dest.read_bytes()
        self.source.write_bytes(self.source.read_bytes() + b"new line\n")
        self.start()
        old = pubdelivery.exchange
        calls = []

        def collide(left, right):
            if not calls:
                intervening = self.tmp / "editor save"
                intervening.write_bytes(b"external save")
                os.replace(intervening, self.dest)
            calls.append(1)
            old(left, right)

        with patch.object(pubdelivery, "exchange", collide):
            self.assertEqual(self.direct("--continue"), 1)
        self.assertEqual(self.dest.read_bytes(), b"external save")
        self.dest.write_bytes(initial)
        self.approve()
        self.assertEqual(self.dest.read_bytes(), self.work.read_bytes())

    def test_gitignore_publication_keeps_audit_ignored(self):
        self.rel = ".gitignore"
        self.dest = self.ignore
        self.source.write_bytes(b"/publist.toml\n")
        self.mapping()
        self.start()
        self.approve(error="would expose")
        self.assertEqual(self.ignore.read_bytes(), b"/publist.toml\n*.git\n")
        (self.root / ".git/info/exclude").write_text("*.git\n")
        self.approve()
        self.assertEqual(self.ignore.read_bytes(), self.source.read_bytes())

    def test_five_accumulated_snapshots_independent_edits_and_reverted_change(self):
        self.mapping({"dev": "full.txt", "less": "less.txt"})
        redacted = self.root / "less.txt"
        full = self.root / "full.txt"
        def original(version):
            return ("private\nanchor\n" + "".join(f"paragraph {n}\n" for n in range(1, version + 1))
                    + ("transient\n" if version in (2, 3) else "") + "end\n").encode()
        self.source.write_bytes(original(0))
        for edition in ("less", "dev"):
            self.start(edition)
            self.assertEqual(self.work.read_bytes(), original(0))
            self.work.write_bytes(original(0).replace(b"private", edition.encode()))
            self.git("add", "--", "content")
            self.approve(edition)
        early = self.state["history"][0]
        self.assertEqual(early["source"], self.state["history"][1]["source"])
        for n in range(1, 6):
            self.source.write_bytes(original(n))
            self.start("dev")
            self.approve("dev")
            self.assertEqual(full.read_bytes(), original(n).replace(b"private", b"dev"))
            self.assertEqual(redacted.read_bytes(), original(0).replace(b"private", b"less"))
        self.assertEqual(self.git("rev-list", "--count", "dev").strip(), b"6")
        heads = self.git("for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
        self.assertEqual(heads, [b"dev", b"rls/dev", b"rls/less"])
        latest = self.state["history"][-1]
        self.assertIn("less  " + early["source"][:12], self.cli("status", "article"))
        self.start("less")
        p = self.state["pending"]
        self.assertEqual((p["base"], p["release_base"], p["source"]),
                         (early["source"], early["approved"], latest["source"]))
        self.assertEqual(self.work.read_bytes(), original(5).replace(b"private", b"less"))
        self.approve("less")
        self.assertEqual(redacted.read_bytes(), self.work.read_bytes())
        self.assertEqual(self.git("rev-parse", "rls/dev").decode().strip(), latest["approved"])
        self.assertEqual(self.state["history"][-1]["source"], latest["source"])

    def test_one_active_review_and_same_commit_can_be_approved_per_edition(self):
        self.mapping({"default": self.rel, "new": "second"})
        initial = self.successful_first()
        self.assertIn("new  -  -  UNPUBLISHED", self.cli("status"))
        self.start("new")
        self.assertIn(b"private-marker", self.work.read_bytes())
        self.start(error="active review for new")
        self.approve(error="active review for new")
        self.git("switch", "--discard-changes", "rls/default")
        self.assertIn("Current branch: rls/default", self.cli("status", "article", "new"))
        self.approve("new")
        self.assertEqual(self.git("rev-parse", "rls/new").decode().strip(), initial)
        self.assertEqual([r["approved"] for r in self.state["history"]], [initial, initial])
        self.start("new")
        self.approve("new", error="Already approved")
        self.assertEqual(len(self.state["history"]), 2)

    def test_staged_approval_on_another_edition_preserves_its_branch_and_destination(self):
        self.mapping({"default": self.rel, "short": "short.txt"})
        first = self.successful_first()
        self.start("short")
        self.git("switch", "--discard-changes", "rls/default")
        self.work.write_text("short edition\n")
        self.git("add", "content")
        self.approve("short")
        chosen = self.state["history"][-1]["approved"]
        self.assertNotEqual(chosen, first)
        self.assertEqual(self.git("rev-parse", "rls/default").decode().strip(), first)
        self.assertEqual(self.git("rev-parse", "HEAD").decode().strip(), chosen)
        self.assertEqual(self.git("branch", "--show-current").strip(), b"")
        self.assertEqual((self.root / "short.txt").read_text(), "short edition\n")
        self.assertTrue(self.dest.read_bytes().startswith(b"redacted"))

    def test_late_edition_and_different_originals_can_have_simultaneous_reviews(self):
        first = self.successful_first()
        self.source.write_bytes(self.source.read_bytes() + b"new\n")
        self.start()
        self.approve()
        self.mapping({"default": self.rel, "later": "new/location"})
        second = self.tmp / "other" / self.source.name
        second.parent.mkdir()
        second.write_text("different original")
        additional = self.tmp / "group/other"
        self.cli("audit-parent", "add", str(additional))
        self.manifest.write_text(self.manifest.read_text() +
            f'[[file]]\nname="other"\nsrc={json.dumps(str(second))}\n'
            '[[file.edition]]\nname="only"\ndst="elsewhere"\n')
        self.start("later")
        self.assertEqual(self.source.read_bytes(), self.work.read_bytes())
        self.assertIsNone(self.state["pending"]["base"])
        self.assertNotEqual(self.state["history"][-1]["approved"], first)
        self.cli("review", "other", "only")
        self.assertEqual((additional / self.audit.name / "content").read_text(), "different original")
        overview = self.cli("status")
        self.assertIn("other  only  -  -  REVIEWING", overview)
        self.assertIn("article  later  -  -  REVIEWING", overview)
        self.assertNotIn("other  only", self.cli("status", "article"))

    def test_changed_destination_mapping_cannot_redirect_a_pinned_review(self):
        self.start()
        p = self.state["pending"].copy()
        self.mapping({"default": "redirected"})
        self.approve(error="pinned destination")
        self.assertEqual(self.state["pending"], p)
        self.assertFalse((self.root / "redirected").exists())
        self.mapping()
        self.approve()

    def test_mapping_collisions_branch_names_aliases_and_unsafe_audit_parent(self):
        seed = self.manifest.read_text()
        other = self.tmp / "other" / self.source.name
        other.parent.mkdir()
        other.write_text("other")
        for suffix, reason in (
            ('[[file.edition]]\nname="default"\ndst="two"', "overlapping edition names"),
            ('[[file.edition]]\nname="default/sub"\ndst="two"', "overlapping edition names"),
            ('[[file.edition]]\nname="bad..name"\ndst="two"', "Invalid Git branch"),
            ('[[file.edition]]\nname="extra"\ndst="publist.toml"', "Overlapping"),
            ('[[file]]\nname="article"\nsrc="/offline"', "Duplicate Original"),
        ):
            with self.subTest(reason=reason, suffix=suffix):
                self.manifest.write_text(seed + suffix + "\n")
                self.start(error=reason)
                self.assertFalse(self.audit.exists())
        self.manifest.write_text(seed)
        (self.tmp / "outside").write_text("occupied")
        self.cli("audit-parent", "set", "../outside", error="not a directory")
        (self.root / "linked").symlink_to(self.tmp, target_is_directory=True)
        self.cli("audit-parent", "set", "linked", error="symlink")
        self.mapping({"one": "one", "two": "two"})
        (self.root / "one").write_text("public")
        os.link(self.root / "one", self.root / "two")
        self.start("one", error="share an inode")

    def test_snapshot_interruption_reuses_pinned_input_with_original_offline(self):
        raw = self.source.read_bytes()
        with patch.object(pubreview, "prepare", side_effect=OSError("interrupted before dev was updated")):
            self.assertEqual(self.direct(), 1)
        initial = self.state["pending"]["source"]
        self.source.unlink()
        with patch.object(pubreview, "merge_candidate", side_effect=OSError("interrupted after snapshot update")):
            self.assertEqual(self.direct(), 1)
        self.assertEqual(self.git("rev-parse", "dev").decode().strip(), initial)
        self.start()
        self.assertEqual(self.work.read_bytes(), raw)
        self.assertEqual(self.git("rev-list", "--count", "dev").strip(), b"1")

    def test_pending_delivery_keeps_completed_baseline_and_retries_cleanup(self):
        first = self.successful_first()
        base = self.state["history"][-1]["source"]
        before = self.dest.read_bytes()
        self.source.write_bytes(self.source.read_bytes() + b"change\n")
        self.start()
        self.dest.write_bytes(b"public edit")
        self.approve(error="Export paused")
        pinned = self.state["pending"]["approved"]
        report = self.cli("status", "article", "default")
        for line in ("Phase: PENDING_DELIVERY", "Import baseline: " + base, "Last approval: " + first):
            self.assertIn(line, report)
        self.dest.write_bytes(before)
        original = pubdelivery.save
        def stop(m, state):
            if state["pending"] is None:
                raise OSError("stopped after installing and cleaning the delivery file")
            original(m, state)
        with patch.object(pubdelivery, "save", stop):
            self.assertEqual(self.direct("--continue"), 1)
        self.assertEqual(self.state["pending"]["phase"], "CLEANUP")
        self.assertFalse(list(self.dest.parent.glob(".pub-delivery-*")))
        self.git("commit", "--allow-empty", "-qm", "Later HEAD")
        self.approve()
        self.assertEqual(self.state["history"][-1]["approved"], pinned)
        self.assertEqual(len(self.state["history"]), 2)
        self.assertIn(pinned, self.approve())

    def test_author_amend_rebase_and_reset_preserve_recorded_state(self):
        first = self.successful_first()
        self.start()
        self.git("switch", "-qc", "draft")
        self.work.write_bytes(self.work.read_bytes() + b"editorial\n")
        self.git("commit", "-qam", "Draft")
        self.git("commit", "--amend", "-qm", "Edited draft")
        self.git("switch", "-qc", "new-base", first)
        (self.audit / "extra").write_text("not an export")
        self.git("add", "extra")
        self.git("commit", "-qm", "Independent base")
        self.git("switch", "-q", "draft")
        self.git("rebase", "new-base")
        expected = self.git("rev-parse", "HEAD").decode().strip()
        self.git("commit", "--allow-empty", "-qm", "Disposable commit")
        self.git("reset", "--hard", expected)
        self.approve()
        self.assertEqual(self.state["history"][-1]["approved"], expected)
        self.assertFalse((self.dest.parent / "extra").exists())
        self.assertIn("tip is preserved", self.cli("status", "article", "default"))

    def test_interrupted_initialization_can_be_resumed_without_touching_another_edition(self):
        import pubaudit
        from pubmanifest import mappings
        self.mapping({"default": self.rel, "short": "short"})
        with patch.object(pubaudit, "save", side_effect=OSError("crash after git init")):
            self.assertEqual(self.direct(), 1)
        self.assertTrue((self.audit / ".git").is_dir())
        self.assertFalse((self.audit / ".git/pub/state.json").exists())
        self.start()
        with pubaudit.locked(mappings(self.root)["article", "default"]):
            self.start("short", error="Another pub command")
        self.assertIn("short  -  -  UNPUBLISHED", self.cli("status"))
        self.assertEqual(self.git("rev-list", "--count", "dev").strip(), b"1")

    def test_same_directory_slot_survives_interruption_after_allocation(self):
        self.mapping(audit_parent="separate/deep")
        self.audit = self.root / "separate/deep" / self.audit.name
        self.work = self.audit / "content"
        self.successful_first()
        self.source.write_bytes(self.source.read_bytes() + b"update\n")
        self.start()
        old_save = pubdelivery.save
        def interrupt(m, state):
            old_save(m, state)
            if state["pending"] and state["pending"]["phase"] == "WRITING":
                raise OSError("power cut after persisting the slot")
        with patch.object(pubdelivery, "save", interrupt):
            self.assertEqual(self.direct("--continue"), 1)
        p = self.state["pending"]
        slot = self.dest.parent / p["slot"]
        self.assertTrue(slot.is_file())
        self.assertTrue(self.git("check-ignore", "--", str(slot), cwd=self.root))
        self.assertEqual(slot.read_bytes(), b"")
        self.approve()
        self.assertEqual(self.dest.read_bytes(), self.work.read_bytes())
        self.assertFalse(slot.exists())

    def test_external_edit_after_interrupted_cleanup_preserves_pending_approval(self):
        self.successful_first()
        before = self.dest.read_bytes()
        self.source.write_bytes(self.source.read_bytes() + b"reviewed\n")
        self.start()
        old_save = pubdelivery.save
        def interrupt(m, state):
            old_save(m, state)
            if state["pending"] and state["pending"]["phase"] == "CLEANUP":
                raise OSError("power cut after replacement")
        with patch.object(pubdelivery, "save", interrupt):
            self.assertEqual(self.direct("--continue"), 1)
        pinned = self.state["pending"]["approved"]
        self.dest.write_text("external edit after replacement")
        self.approve(error="Export paused")
        self.assertEqual(self.dest.read_text(), "external edit after replacement")
        self.assertEqual(len(self.state["history"]), 1)
        self.dest.write_bytes(before)
        self.approve()
        self.assertEqual(self.state["history"][-1]["approved"], pinned)

    def test_unexpected_dev_tip_is_reported_without_moving_it(self):
        self.successful_first()
        snapshot = self.state["source_head"]
        self.git("switch", "-q", "dev")
        self.git("commit", "--allow-empty", "-qm", "Author's independent work")
        independent = self.git("rev-parse", "HEAD")
        self.start(error="dev moved")
        self.assertEqual(self.git("rev-parse", "dev"), independent)
        self.assertIsNone(self.state["pending"])
        self.git("branch", "keep", "dev")
        self.git("reset", "--hard", snapshot)
        self.start()
        self.assertEqual(self.git("rev-parse", "keep"), independent)

    def test_directories_only_ignore_is_insufficient_for_delivery_slots(self):
        self.ignore.write_text("/publist.toml\n*.git/\n")
        self.start(error="ignore rule for docs/.pub-delivery-")
        self.assertFalse(self.audit.exists())

    def test_checkout_guard_ignores_display_preferences_and_honors_excludes(self):
        self.start()
        self.git("config", "status.showUntrackedFiles", "no")
        self.git("config", "diff.pubtext.textconv", "false")
        (self.audit / ".git/info/exclude").write_text("ignored\n")
        (self.audit / "ignored").write_text("author's private notes")
        draft = self.audit / "untracked\n?? file"
        draft.write_text("manual draft")
        self.approve(error="Unstaged or untracked")
        self.assertFalse(self.dest.exists())
        draft.unlink()
        self.approve()
        self.assertEqual(self.dest.read_bytes(), self.source.read_bytes())

    def test_three_distinct_encodings_preserve_raw_conflict_stages(self):
        import codecs
        base = b"same text\n"
        ours = codecs.BOM_UTF16_LE + base.decode().encode("utf-16-le")
        incoming = codecs.BOM_UTF8 + base
        self.source.write_bytes(base)
        self.start()
        self.work.write_bytes(ours)
        self.git("add", "content")
        self.approve()
        self.source.write_bytes(incoming)
        self.assertIn("Resolve and stage", self.start())
        for stage, contents in enumerate((base, ours, incoming), 1):
            self.assertEqual(self.git("show", f":{stage}:content"), contents)
        self.approve(error="conflicted")
        self.work.write_bytes(incoming)
        self.git("add", "content")
        self.approve()
        self.assertEqual(self.dest.read_bytes(), incoming)


if __name__ == "__main__":
    unittest.main()
