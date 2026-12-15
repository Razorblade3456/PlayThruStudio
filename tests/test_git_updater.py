"""Exercise update transactions in disposable repositories."""
import shutil
from pathlib import Path
import tempfile
import unittest

import git_updater as updater


@unittest.skipUnless(shutil.which("git"), "Git is required")
class GitUpdateTest(unittest.TestCase):
    def setUp(self):
        scratch=tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root=Path(scratch.name)
        self.remote=self.root/"remote.bundle"
        self.author=self.root/"author"
        self.install=self.root/"install"
        self.author.mkdir()
        updater.git(self.author,"init","--initial-branch=main")
        updater.git(self.author,"config","user.email","fixture@example.invalid")
        updater.git(self.author,"config","user.name","Fixture Author")
        (self.author/"studio.py").write_text("first = True\n")
        (self.author/"VERSION.txt").write_text("1.0.0\n")
        (self.author/".gitignore").write_text("/exports/\n")
        self.publish("Initial version")
        updater.git(self.root,"clone",str(self.remote),str(self.install))
        (self.install/"exports").mkdir()
        self.personal=self.install/"exports"/"private.txt"
        self.personal.write_text("personal footage placeholder")
        (self.author/"studio.py").write_text("second = True\n")
        (self.author/"VERSION.txt").write_text("2.0.0\n")
        self.publish("Second version")
        self.job=self.root/"userdata"/"updates"/"fixture"
        self.job.mkdir(parents=True)

    def publish(self,message):
        updater.git(self.author,"add",".")
        updater.git(self.author,"commit","-m",message)
        temporary=self.root/"new.bundle"
        updater.git(self.author,"bundle","create",str(temporary),"HEAD","main")
        temporary.replace(self.remote)

    def check(self):
        return {**updater.check_update(self.install),"port":8755}

    def test_fast_forward_preserves_personal_files_and_keeps_recovery_branch(self):
        plan=self.check()
        self.assertTrue(plan["available"])
        self.assertEqual((plan["current"],plan["latest"]),("1.0.0","2.0.0"))
        verified=[]
        def verify(root,before,after,report):
            self.assertEqual(updater.revision(root),before)
            verified.append(after)
        def start(root,port,job):
            self.assertEqual(updater.revision(root),plan["after"])
            self.assertEqual(self.personal.read_text(),"personal footage placeholder")
            self.assertEqual(port,8755)
            return "verified"
        self.assertEqual(updater.apply_plan(self.install,plan,self.job,verify,start),"verified")
        self.assertEqual(verified,[plan["after"]])
        backup="playthru-before-"+plan["before"][:12]
        self.assertEqual(updater.revision(self.install,backup),plan["before"])

    def test_dirty_and_interrupted_preflight_leave_head_and_worktree_untouched(self):
        plan=self.check()
        original=(self.install/"studio.py").read_text()
        (self.install/"studio.py").write_text("local edits")
        with self.assertRaisesRegex(ValueError,"local changes"):
            updater.guard(self.install,plan["branch"],plan["before"],plan["after"])
        self.assertEqual((self.install/"studio.py").read_text(),"local edits")
        (self.install/"studio.py").write_text(original)
        def failed(*_):raise ValueError("Simulated interrupted dependency check")
        updater.apply_plan(self.install,plan,self.job,failed,lambda *_:"old version reopened")
        self.assertEqual(updater.revision(self.install),plan["before"])
        self.assertEqual(self.personal.read_text(),"personal footage placeholder")

    def test_failed_restart_recovers_without_rewriting_the_tracked_branch(self):
        plan=self.check()
        attempts=[]
        def start(root,*_):
            head=updater.revision(root)
            attempts.append(head)
            if head==plan["after"]:raise ValueError("Simulated failed startup")
            return "recovered"
        self.assertEqual(updater.apply_plan(self.install,plan,self.job,lambda *_:None,start),"recovered")
        self.assertEqual(attempts,[plan["after"],plan["before"]])
        self.assertEqual(updater.revision(self.install,"main"),plan["after"])
        self.assertEqual(self.personal.read_text(),"personal footage placeholder")

    def test_failed_fetch_does_not_change_the_installation(self):
        before=updater.revision(self.install)
        updater.git(self.install,"remote","set-url","origin",str(self.root/"missing.git"))
        with self.assertRaises(ValueError):self.check()
        self.assertEqual(updater.revision(self.install),before)
        self.assertEqual(self.personal.read_text(),"personal footage placeholder")


    def test_remote_cannot_replace_personal_paths(self):
        (self.author/"exports").mkdir()
        (self.author/"exports"/"private.txt").write_text("remote replacement")
        updater.git(self.author,"add","-f","exports/private.txt")
        self.publish("Accidental tracked export")
        plan=self.check()
        with self.assertRaisesRegex(ValueError,"personal-data path"):
            updater.prepare(self.install,self.job.parent.parent,plan,8755)
        self.assertEqual(self.personal.read_text(),"personal footage placeholder")
        self.assertEqual(updater.revision(self.install),plan["before"])
