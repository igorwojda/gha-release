import unittest
from unittest.mock import patch
from promote import promote

SHA, OLD = "a" * 40, "b" * 40
TAG = "v2.0.0"


class PromotionTest(unittest.TestCase):
    def setUp(self):
        self.main, self.tag, self.posts = OLD, SHA, []
        self.latest = dict(tag_name=TAG, prerelease=False, draft=False)
        self.ancestor = True
        patcher = patch("promote.api", self.api)
        patcher.start()
        self.addCleanup(patcher.stop)

    def api(self, path, method="GET", **body):
        if method != "GET":
            self.posts.append((path, method, body))
            if method == "PATCH":
                self.main = body["sha"]
            return
        if path.startswith("compare/"):
            return {"merge_base_commit": {"sha": path[8:48] if self.ancestor else ""}}
        return {"releases/latest": self.latest, "git/ref/heads/main": {"object": {"sha": self.main}},
                "git/ref/heads/dev": {"object": {"sha": SHA}},
                "git/matching-refs/tags/" + TAG: [],
                "commits/refs/tags/" + TAG: {"sha": self.tag}}[path]

    def test_release_and_retry(self):
        for _ in range(2):
            promote(TAG, SHA, "release", "refs/tags/" + TAG, "release")
        self.assertEqual(self.posts[0][2]["context"], "Stable publication")
        self.assertEqual(self.posts[1:], [("git/refs/heads/main", "PATCH", dict(sha=SHA, force=False))])

    def test_manual(self):
        promote(TAG, SHA, "manual", "refs/heads/dev", "workflow_dispatch")
        self.assertEqual(self.posts[0], ("git/refs", "POST", dict(ref="refs/tags/" + TAG, sha=SHA)))

    def test_reject(self):
        for change in (dict(prerelease=True), dict(draft=True), dict(tag_name="v2.0.1")):
            with patch.dict(self.latest, change), self.assertRaises(ValueError):
                promote(TAG, SHA, "release", "refs/heads/dev", "push")
        with self.assertRaises(ValueError):
            promote(TAG, SHA, "manual", "refs/heads/main", "workflow_dispatch")
        with self.assertRaises(ValueError):
            promote(TAG + "-dev.2", SHA, "release", "refs/heads/dev", "push")
        self.tag = OLD
        with self.assertRaises(ValueError):
            promote(TAG, SHA, "release", "refs/heads/dev", "push")
        self.ancestor = False
        with self.assertRaises(ValueError):
            promote(TAG, SHA, "manual", "refs/heads/dev", "workflow_dispatch")
        self.assertFalse(self.posts)
