#!/usr/bin/env python3
"""用 GitHub Releases 重写 README 里的「最近版本」折叠块。

数据来源是 public 仓库（默认 rizona27/fundlink）已发布的 Release：
tag 作为版本号，Release body 作为更新内容。因此发版后无需再手改 README。

README 中必须存在这两个标记（生成器只替换两者之间的内容）：

    <!-- CHANGELOG:START -->
    <!-- CHANGELOG:END -->

用法（在仓库根目录执行）：

    python scripts/update_readme_changelog.py
    python scripts/update_readme_changelog.py --repo rizona27/fundlink --limit 5

环境变量 GITHUB_TOKEN 可选，用于提高 GitHub API 限额。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

START_MARK = "<!-- CHANGELOG:START -->"
END_MARK = "<!-- CHANGELOG:END -->"

DEFAULT_REPO = "rizona27/fundlink"
DEFAULT_LIMIT = 5

# 只接受 vX.Y.Z / X.Y.Z 形式的 tag，beta 等非正式标签一律跳过
VERSION_RE = re.compile(r"^v?(\d+\.\d+\.\d+)$")


def fetch_releases(repo: str, per_page: int = 20) -> list[dict]:
    """按发布时间倒序返回已发布（非草稿 / 非预发布）的 Release。"""
    url = f"https://api.github.com/repos/{repo}/releases?per_page={per_page}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "fundlink-readme-changelog",
    }
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GitHub API {e.code}: {e.reason}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"GitHub API 请求失败: {e.reason}") from e

    if not isinstance(data, list):
        raise RuntimeError("GitHub API 返回格式异常（期望数组）")

    releases = [r for r in data if not r.get("draft") and not r.get("prerelease")]
    releases.sort(key=lambda r: r.get("published_at") or r.get("created_at") or "",
                  reverse=True)
    return releases


def condense_notes(body: str) -> str:
    """把 Release body 压成 README 用的一行描述。"""
    for raw in (body or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        # 跳过纯标题行（如 "## 更新内容"），取真正的正文
        if re.match(r"^#{1,6}\s+", line):
            continue
        line = re.sub(r"^[-*+]\s+", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            return line
    return "版本更新"


def build_entries(releases: list[dict], limit: int) -> list[str]:
    entries = []
    seen: set[str] = set()
    for rel in releases:
        m = VERSION_RE.match((rel.get("tag_name") or "").strip())
        if not m:
            continue
        version = m.group(1)
        if version in seen:
            continue
        seen.add(version)
        entries.append(f"- **v{version}** — {condense_notes(rel.get('body'))}")
        if len(entries) >= limit:
            break
    return entries


def rewrite_readme(readme: Path, entries: list[str]) -> bool:
    text = readme.read_bytes().decode("utf-8")
    start = text.find(START_MARK)
    end = text.find(END_MARK)
    if start < 0 or end < 0 or end <= start:
        raise RuntimeError(f"{readme} 中缺少 {START_MARK} / {END_MARK} 标记")

    block = f"{START_MARK}\n\n" + "\n".join(entries) + f"\n\n{END_MARK}"
    new_text = text[:start] + block + text[end + len(END_MARK):]
    if new_text == text:
        return False
    readme.write_bytes(new_text.encode("utf-8"))
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="用 GitHub Releases 更新 README 最近版本块")
    parser.add_argument("--repo", default=os.getenv("GITHUB_REPOSITORY") or DEFAULT_REPO,
                        help=f"Release 所在仓库，默认 {DEFAULT_REPO}")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help=f"保留的版本条数，默认 {DEFAULT_LIMIT}")
    parser.add_argument("--readme", default="README.md", help="README 路径，默认 README.md")
    args = parser.parse_args()

    readme = Path(args.readme)
    if not readme.exists():
        print(f"❌ 找不到 {readme}", file=sys.stderr)
        return 1

    try:
        releases = fetch_releases(args.repo)
        entries = build_entries(releases, args.limit)
        if not entries:
            raise RuntimeError(f"{args.repo} 没有可用的正式 Release")
        changed = rewrite_readme(readme, entries)
    except RuntimeError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1

    print(f"✅ 已从 {args.repo} 读取 {len(entries)} 个版本")
    for line in entries:
        print(f"   {line}")
    print("   已写入 README" if changed else "   README 无变化")
    return 0


if __name__ == "__main__":
    sys.exit(main())
