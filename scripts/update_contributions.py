"""Rebuild the Open Source Contributions section of README.md from GitHub.

Only the text between the OSS:START and OSS:END comments is rewritten.
Needs a token in GITHUB_TOKEN. Uses the Python standard library only.
"""
import datetime
import json
import os
import re
import urllib.request

USER = "ArnabOPP"
SINCE = "2026-11-01"
START, END = "<!-- OSS:START -->", "<!-- OSS:END -->"

# Pull requests that GitHub shows as closed, but whose commits the maintainer
# cherry-picked. Add to this list if that happens again.
LANDED_ANYWAY = {("Graphify-Labs/graphify", 5377), ("Graphify-Labs/graphify", 5378)}
# Repositories to leave out.
SKIP = {"akash-manna-sky/gemini-cli"}

# Hand-written summaries: repository -> (the PRs it describes, text).
# Later merged PRs in these repositories are added with their titles.
SUMMARIES = {
    "sugarlabs/musicblocks": ({10520, 10519, 10516, 10510}, "Keyboard and screen-reader accessibility for blocks, plus test coverage"),
    "awslabs/aws-support-tools": ({353, 352, 351}, "MWAA network check and test fixes, EC2 script crash fix"),
    "Graphify-Labs/graphify": ({5377, 5378}, "`affected` MCP tool and C# static-member call resolution (landed by cherry-pick)"),
    "TheHPXProject/hpx": ({8250}, "Different-type sentinels in parallel ranges set operations (C++)"),
    "pgadmin-org/pgadmin4": ({10788}, "Permission enforcement on ad hoc server connections"),
    "microsoft/vscode-docs": ({10849}, "Node.js tutorial breakpoint fix"),
    "mesa/mesa": ({4157}, "Data recorder test fix"),
    "pollinations/pollinations": ({20406}, "Reference-image limit for Nova 2 Lite"),
    "necoz-oss/is-kit": ({461}, "Docs on discriminated-union narrowing"),
    "AOSSIE-Org/Rein": ({503}, "Server crash and dropped token-save fixes, with tests"),
    "Flared/docs-api": ({280}, "Basic auth documentation for token generation"),
    "osrf/buildfarm-tools": ({292}, "Docs cleanup and broken link fixes"),
}

QUERY = """query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 100, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { number title state repository { nameWithOwner isPrivate } } }
  }
}"""


def fetch():
    pulls, after = [], None
    q = f"author:{USER} is:pr -user:{USER} created:>={SINCE} sort:created-desc"
    while True:
        request = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": QUERY, "variables": {"q": q, "after": after}}).encode(),
            headers={"Authorization": "bearer " + os.environ["GITHUB_TOKEN"]},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            body = json.load(response)
        if body.get("errors"):
            raise SystemExit(f"GitHub API error: {body['errors']}")
        search = body["data"]["search"]
        pulls += [n for n in search["nodes"] if n]
        if not search["pageInfo"]["hasNextPage"]:
            return pulls
        after = search["pageInfo"]["endCursor"]


def clean(title):
    """Make a PR title safe to put inside a table cell."""
    title = re.sub(r"^(\w+(\([^)]*\))?!?:|\[[^\]]*\])\s*", "", title).strip()
    title = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([|\[\]*_@])", r"\\\1", title)


def repo_link(repo):
    return f"[**{repo}**](https://github.com/{repo})"


def pr_link(repo, number):
    return f"[#{number}](https://github.com/{repo}/pull/{number})"


def build(pulls):
    landed, opened = {}, {}
    for p in pulls:
        repo = p["repository"]["nameWithOwner"]
        if p["repository"]["isPrivate"] or repo in SKIP:
            continue
        if p["state"] == "MERGED" or (repo, p["number"]) in LANDED_ANYWAY:
            landed.setdefault(repo, {})[p["number"]] = p["title"]
        elif p["state"] == "OPEN":
            opened.setdefault(repo, []).append(p["number"])

    def by_size(item):
        return (-len(item[1]), item[0].lower())

    count = sum(len(v) for v in landed.values())
    lines = [
        "## 🌍 Open Source Contributions",
        "",
        f"> **{count} pull requests landed upstream across {len(landed)} projects** since November 2026",
        "",
        "| Project | What landed | PRs |",
        "|---|---|---|",
    ]
    for repo, prs in sorted(landed.items(), key=by_size):
        known, summary = SUMMARIES.get(repo, (set(), ""))
        extra = [clean(prs[n]) for n in sorted(prs, reverse=True) if n not in known]
        if len(extra) > 3:
            extra = extra[:3] + [f"and {len(extra) - 3} more"]
        text = "; ".join(([summary] if summary else []) + extra)
        links = " · ".join(pr_link(repo, n) for n in sorted(prs, reverse=True))
        lines.append(f"| {repo_link(repo)} | {text} | {links} |")

    waiting = sum(len(v) for v in opened.values())
    if waiting:
        lines += [
            "",
            "<details>",
            f"<summary><b>🔄 {waiting} more pull requests open across {len(opened)} projects</b></summary>",
            "<br/>",
            "",
        ]
        for repo, numbers in sorted(opened.items(), key=by_size):
            lines.append(f"- {repo_link(repo)} — {', '.join(pr_link(repo, n) for n in sorted(numbers, reverse=True))}")
        lines += ["", "</details>"]
    return lines


def update(text, lines, today):
    """Return the new README, or the old one if only the date would change."""
    newline = "\r\n" if "\r\n" in text else "\n"
    if text.count(START) != 1 or text.count(END) != 1:
        raise SystemExit("README.md needs exactly one OSS:START and one OSS:END comment")
    head, rest = text.split(START)
    old, tail = rest.split(END)
    stamp = re.compile(r" · \*last updated [^*]*\*")
    block = newline + newline.join(lines) + newline
    if stamp.sub("", old) == block:
        return text
    lines = list(lines)
    lines[2] += f" · *last updated {today.day} {today:%b %Y}*"
    return head + START + newline + newline.join(lines) + newline + END + tail


def main():
    pulls = fetch()
    if not pulls:
        raise SystemExit("No pull requests returned; leaving README.md alone")
    with open("README.md", encoding="utf-8", newline="") as f:
        old = f.read()
    new = update(old, build(pulls), datetime.datetime.now(datetime.timezone.utc))
    if new == old:
        print("Nothing changed")
        return
    with open("README.md", "w", encoding="utf-8", newline="") as f:
        f.write(new)
    print("README.md updated")


if __name__ == "__main__":
    main()
