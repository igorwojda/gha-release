"""Promote a published dev commit without rewriting branches or moving tags."""
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def api(path, method="GET", **body):
    url = f"{os.environ['GITHUB_API_URL']}/repos/{os.environ['GITHUB_REPOSITORY']}/{path}"
    request = Request(url, method=method, headers={
        "Authorization": "Bearer " + os.environ["TOKEN"],
        "Content-Type": "application/json",
    }, data=json.dumps(body).encode() if body else None)
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def promote(tag, sha, mode, ref, event):
    require(re.fullmatch("[0-9a-f]{40}", sha), "Expected a full commit SHA")
    require(mode in ("release", "manual", "published", "tagged"), "Unknown mode")
    require(re.fullmatch(r"v?\d+\.\d+\.\d+", tag) or
            (mode == "published" and tag == "published-" + sha),
            "Expected a stable version or immutable publication ID")
    require(ref == "refs/heads/dev" or
            (mode in ("release", "tagged") and ref == "refs/tags/" + tag),
            "Run on dev or the matching published tag")
    if mode == "manual":
        require(event == "workflow_dispatch", "Manual promotion requires dispatch")
        require(api("git/ref/heads/dev")["object"]["sha"] == sha, "Stale dispatch")
    if mode == "release":
        release = api("releases/latest")
        require(release["tag_name"] == tag and not release["draft"] and not release["prerelease"],
                "Expected the latest published stable release")

    def contains(base, head):
        return api(f"compare/{base}...{head}")["merge_base_commit"]["sha"] == base

    require(contains(sha, "dev"), "Commit is outside dev")
    main = api("git/ref/heads/main")["object"]["sha"]
    require(main == sha or contains(main, sha), "Refusing to rewind or diverge from main")
    if mode in ("manual", "published"):
        # A retry may find its own tag. Never update an existing tag.
        name = "refs/tags/" + tag
        if not any(row["ref"] == name for row in api("git/matching-refs/tags/" + tag)):
            api("git/refs", "POST", ref=name, sha=sha)
    require(api("commits/refs/tags/" + tag)["sha"] == sha, "Tag and published commit differ")
    if main != sha:
        api("statuses/" + sha, "POST", state="success", context="Stable publication",
            description="Published " + tag)
        # The rules engine can briefly see a pending status after a successful POST.
        # Retry only validation errors, never bypass protection or overwrite a newer tip.
        for delay in (0, 3, 6, 12):
            if delay:
                time.sleep(delay)
                current = api("git/ref/heads/main")["object"]["sha"]
                if current == sha:
                    break
                require(current == main, "Another publication moved main")
                require(api("commits/refs/tags/" + tag)["sha"] == sha, "Tag changed during promotion")
                if mode == "release":
                    require(api("releases/latest")["tag_name"] == tag, "Release superseded")
            try:
                api("git/refs/heads/main", "PATCH", sha=sha, force=False)
                break
            except HTTPError as error:
                if error.code != 422 or delay == 12:
                    raise
                print("Waiting for GitHub to apply the publication status", flush=True)
    require(api("git/ref/heads/main")["object"]["sha"] == sha, "Promotion not confirmed")
    print(f"Verified main at {tag} ({sha})")


if __name__ == "__main__":
    promote(*(os.environ[k] for k in ("TAG", "TARGET", "MODE", "GITHUB_REF", "GITHUB_EVENT_NAME")))
