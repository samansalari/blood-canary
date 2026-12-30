"""Refresh public repository names from GitHub's code index using an authenticated gh CLI."""

import json
from pathlib import Path
import subprocess
import time


def fetch(query, page):
    for attempt in range(4):
        if attempt:
            time.sleep(65)
        result = subprocess.run(
            [
                "gh",
                "api",
                "-X",
                "GET",
                "search/code",
                "-f",
                "q=" + query,
                "-F",
                "per_page=100",
                "-F",
                f"page={page}",
            ],
            capture_output=True,
            timeout=90,
        )
        if b"Resource not accessible by integration" in result.stderr:
            raise ValueError("token lacks code search")
        if result.returncode == 0:
            data = json.loads(result.stdout)
            if not data["incomplete_results"]:
                return data
    raise ValueError("incomplete GitHub code search")


def repositories(filename, low=0, high=1048576, request=fetch):
    query = f"filename:{filename} path:/ size:{low}..{high}"
    result = request(query, 1)
    total = result["total_count"]
    if total > 1000:
        if low == high:
            raise ValueError("code search range saturated")
        # Most manifests are short. Avoid repeatedly bisecting a mostly empty range.
        mid = min(low + 300, (low + high) // 2)
        yield from repositories(filename, low, mid, request)
        yield from repositories(filename, mid + 1, high, request)
        return
    for page in range(1, (total + 99) // 100 + 1):
        if page > 1:
            result = request(query, page)
        if not result["items"]:
            raise ValueError("short GitHub code search")
        for item in result["items"]:
            repo = item["repository"]
            if item["path"] == filename and not repo["private"] and not repo["fork"]:
                yield repo["full_name"]


def refresh():
    names = set()
    for manifest in ("package.blood", "workspace.blood"):
        names.update(repositories(manifest))

    if not names:
        raise ValueError("empty code search")
    return sorted(names, key=str.lower)


if __name__ == "__main__":
    Path("automation/manifest-seeds.txt").write_text("".join(n + "\n" for n in refresh()))
