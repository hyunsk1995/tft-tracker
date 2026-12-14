import shutil
import subprocess
import unittest
import unittest.mock
from pathlib import Path

import publish
from tests.helpers import in_temp_dir


def git(*args: str, cwd: str | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


@unittest.skipUnless(shutil.which("git"), "git이 필요한 테스트")
class PublishTest(unittest.TestCase):
    def setUp(self):
        tmp = in_temp_dir()
        self.root = Path(tmp.__enter__())
        self.addCleanup(tmp.__exit__, None, None, None)
        git("init", "-q", "--bare", "remote.git")
        self.clone("work")
        (self.root / "work" / "docs").mkdir()
        (self.root / "work" / "docs" / "index.html").write_text("v1")
        git("add", ".", cwd="work")
        git("commit", "-qm", "init", cwd="work")
        git("push", "-q", "origin", "HEAD", cwd="work")

    def clone(self, name: str) -> None:
        git("clone", "-q", "remote.git", name)
        git("config", "user.email", "test@example.com", cwd=name)
        git("config", "user.name", "test", cwd=name)

    def publish_from_work(self) -> None:
        import contextlib
        import io
        import os
        os.chdir(self.root / "work")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                # git의 출력은 가리지 못하므로 조용히 돌리도록 감싼다
                real_run = subprocess.run

                def quiet(cmd, **kw):
                    kw.setdefault("capture_output", True)
                    return real_run(cmd, **kw)

                with unittest.mock.patch.object(publish.subprocess, "run", quiet):
                    publish.publish_to_pages()
        finally:
            os.chdir(self.root)

    def remote_log(self) -> list[str]:
        return git("log", "--format=%s", cwd="remote.git").split("\n")[:-1]

    def test_commits_and_pushes_changes(self):
        (self.root / "work" / "docs" / "index.html").write_text("v2")
        self.publish_from_work()
        log = self.remote_log()
        self.assertEqual(len(log), 2)
        self.assertTrue(log[0].startswith("update "))

    def test_no_change_means_no_commit(self):
        self.publish_from_work()
        self.assertEqual(self.remote_log(), ["init"])

    def test_rebases_when_remote_is_ahead(self):
        self.clone("other")
        (self.root / "other" / "unrelated.txt").write_text("x")
        git("add", ".", cwd="other")
        git("commit", "-qm", "someone else", cwd="other")
        git("push", "-q", cwd="other")

        (self.root / "work" / "docs" / "index.html").write_text("v2")
        self.publish_from_work()
        log = self.remote_log()
        self.assertEqual(len(log), 3)
        self.assertTrue(log[0].startswith("update "))
        self.assertEqual(log[1], "someone else")

    def test_raises_when_push_keeps_failing(self):
        git("remote", "set-url", "origin", str(self.root / "missing.git"), cwd="work")
        (self.root / "work" / "docs" / "index.html").write_text("v2")
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish_from_work()


if __name__ == "__main__":
    import unittest.mock
    unittest.main()
