#!/usr/bin/env python3
"""
Extract release notes from CHANGELOG.md for GitHub Releases.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ReleaseData:
    raw_version: str
    tag_name: str
    date: str
    is_prerelease: bool
    title: str
    body: str


VERSION_HEADER_PATTERN = re.compile(
    r"^##\s+\[?v?([0-9]+\.[0-9]+(?:\.[0-9]+)?(?:-[a-zA-Z0-9.\-_]+)?)\]?(?:\s*-\s*([0-9]{4}-[0-9]{2}-[0-9]{2}))?(?:\s*\((.*?)\))?",
    re.MULTILINE,
)


def parse_changelog(
    content: str,
    target_version: str | None = None,
    is_prerelease_override: bool | None = None,
    title_override: str | None = None,
) -> ReleaseData:
    """
    Parses CHANGELOG.md content and extracts either the targeted version or the first/latest release.
    Allows overriding pre-release status and release title.
    """
    matches = list(VERSION_HEADER_PATTERN.finditer(content))
    if not matches:
        raise ValueError("No valid version headers found in CHANGELOG.md")

    chosen_match_idx = None
    if target_version:
        cleaned_target = target_version.lstrip("v").strip()
        for idx, m in enumerate(matches):
            if m.group(1) == cleaned_target:
                chosen_match_idx = idx
                break
        if chosen_match_idx is None:
            raise ValueError(f"Version '{target_version}' not found in CHANGELOG.md")
    else:
        chosen_match_idx = 0

    match = matches[chosen_match_idx]
    version = match.group(1)
    date = match.group(2) or "Unknown date"
    extra_tag = match.group(3) or ""

    # Calculate content boundary
    start_pos = match.end()
    end_pos = matches[chosen_match_idx + 1].start() if chosen_match_idx + 1 < len(matches) else len(content)

    raw_body = content[start_pos:end_pos].strip()

    # Clean trailing horizontal rules or separators
    cleaned_body_lines = []
    for line in raw_body.splitlines():
        if line.strip() in ("---", "***", "___"):
            continue
        cleaned_body_lines.append(line)
    body = "\n".join(cleaned_body_lines).strip()

    # Determine if prerelease
    if is_prerelease_override is not None:
        is_prerelease = is_prerelease_override
    else:
        is_prerelease = (
            bool(re.search(r"-(exp|alpha|beta|rc|dev|preview)", version, re.IGNORECASE))
            or "experimental" in extra_tag.lower()
            or "beta" in extra_tag.lower()
        )

    tag_name = f"v{version}"
    if title_override:
        title = title_override
    else:
        title = f"Techiee v{version}"
        if extra_tag:
            title += f" ({extra_tag})"

    return ReleaseData(
        raw_version=version,
        tag_name=tag_name,
        date=date,
        is_prerelease=is_prerelease,
        title=title,
        body=body,
    )


def format_release_markdown(release: ReleaseData, repo: str = "MerBudd/Techiee.py", branch: str = "main") -> str:
    """
    Formats release notes into a beautiful, styled Markdown document with dynamic theme support.
    """
    status_label = "🧪 Pre-release (Experimental)" if release.is_prerelease else "🚀 Stable Release"

    light_logo_url = f"https://github.com/{repo}/raw/{branch}/assets/Techiee-light.png"
    dark_logo_url = f"https://github.com/{repo}/raw/{branch}/assets/Techiee-dark.png"
    setup_url = f"https://github.com/{repo}/blob/{branch}/SETUP.md"
    changelog_url = f"https://github.com/{repo}/blob/{branch}/CHANGELOG.md"
    issues_url = f"https://github.com/{repo}/issues"

    header = f"""<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="{light_logo_url}">
  <source media="(prefers-color-scheme: light)" srcset="{dark_logo_url}">
  <img alt="Techiee Logo" src="{light_logo_url}" width="280" />
</picture>

# {release.title}

`📅 {release.date}` &nbsp;•&nbsp; `{status_label}`

---

</div>

### 📝 What's Changed in this Release
"""

    footer = f"""

---

<div align="center">

**[📖 Setup & Install Guide]({setup_url})** &nbsp;•&nbsp; **[📜 Full Changelog]({changelog_url})** &nbsp;•&nbsp; **[🐛 Report Issue]({issues_url})**

<sub>Made with ❤️ by Techiee contributors</sub>

</div>
"""

    return header + release.body + footer


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract release notes from CHANGELOG.md")
    parser.add_argument("--changelog", default="CHANGELOG.md", help="Path to CHANGELOG.md")
    parser.add_argument("--version", default=None, help="Target version to extract (optional)")
    parser.add_argument("--title", default=None, help="Custom title override (optional)")
    parser.add_argument(
        "--prerelease",
        default="auto",
        choices=["auto", "true", "false"],
        help="Override pre-release status ('true', 'false', or 'auto')",
    )
    parser.add_argument("--repo", default=os.getenv("GITHUB_REPOSITORY", "MerBudd/Techiee.py"), help="Repository name")
    parser.add_argument(
        "--branch",
        default=os.getenv("GITHUB_REF_NAME") or os.getenv("GITHUB_DEFAULT_BRANCH") or "main",
        help="Branch or ref name for links and assets",
    )
    parser.add_argument("--output-file", default="release_notes.md", help="Path to write the release notes")
    parser.add_argument("--github-output", action="store_true", help="Set outputs for GitHub Actions step")

    args = parser.parse_args()

    changelog_path = Path(args.changelog)
    if not changelog_path.exists():
        sys.exit(f"Error: Changelog not found at {changelog_path}")

    prerelease_override = None
    if args.prerelease == "true":
        prerelease_override = True
    elif args.prerelease == "false":
        prerelease_override = False

    content = changelog_path.read_text(encoding="utf-8")
    try:
        release = parse_changelog(
            content,
            target_version=args.version,
            is_prerelease_override=prerelease_override,
            title_override=args.title if args.title and args.title.strip() else None,
        )
    except ValueError as err:
        sys.exit(f"Error: {err}")

    formatted_notes = format_release_markdown(release, repo=args.repo, branch=args.branch)

    out_file = Path(args.output_file)
    out_file.write_text(formatted_notes, encoding="utf-8")
    print(f"Generated release notes for {release.tag_name} at {out_file}")

    if args.github_output:
        gh_output_path = os.getenv("GITHUB_OUTPUT")
        if gh_output_path:
            with open(gh_output_path, "a", encoding="utf-8") as f:
                f.write(f"tag_name={release.tag_name}\n")
                f.write(f"version={release.raw_version}\n")
                f.write(f"release_date={release.date}\n")
                f.write(f"release_title={release.title}\n")
                f.write(f"is_prerelease={'true' if release.is_prerelease else 'false'}\n")
                f.write(f"notes_file={args.output_file}\n")


if __name__ == "__main__":
    main()
