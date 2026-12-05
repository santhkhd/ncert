"""
Manifest Builder, Catalogue Exporter, and Secure GitHub Publisher for ncert-learning-content.
Reads GITHUB_TOKEN strictly from environment variables (never hardcoded or stored in APK).
"""

from __future__ import annotations

import argparse
import base64
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

from validator import build_chapter_id, slugify_subject, validate_file


def export_textbook_catalogue(books_json_path: Path, out_index_path: Path) -> Dict[str, Any]:
    books = json.loads(books_json_path.read_text(encoding="utf-8"))
    index_items: List[Dict[str, Any]] = []
    for book in books:
        cls = int(book.get("class") or 0)
        if not (1 <= cls <= 12):
            continue
        chapters = []
        for ch in (book.get("chapters") or []):
            ch_num = int(ch.get("num") or 1)
            subj = str(book.get("subject") or "").strip()
            chapters.append({
                "id": build_chapter_id(cls, subj, ch_num),
                "chapter_number": ch_num,
                "chapter_title": str(ch.get("name") or f"Chapter {ch_num}").strip(),
                "pdf_url": str(ch.get("pdf_url") or "").strip(),
            })
        index_items.append({
            "book_code": str(book.get("code") or "").strip(),
            "title": str(book.get("title") or "").strip(),
            "class": cls,
            "subject": str(book.get("subject") or "").strip(),
            "language": str(book.get("language") or "English").strip(),
            "chapters": chapters,
        })

    payload = {
        "schema_version": "1.0",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "book_count": len(index_items),
        "books": index_items,
    }
    out_index_path.parent.mkdir(parents=True, exist_ok=True)
    out_index_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def rebuild_manifest(repo_dir: Path, raw_base_url: str = "") -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    base = raw_base_url.rstrip("/")

    for json_file in sorted(repo_dir.glob("class-*/*/*.json")):
        res = validate_file(json_file)
        if not res.is_valid:
            raise ValueError(f"Cannot build manifest; invalid chapter {json_file}: {res.errors}")

        data = json.loads(json_file.read_text(encoding="utf-8"))
        rel_path = json_file.relative_to(repo_dir).as_posix()
        json_url = f"{base}/{rel_path}" if base else rel_path
        mtime = datetime.datetime.fromtimestamp(json_file.stat().st_mtime, datetime.timezone.utc).strftime("%Y-%m-%d")

        entries.append({
            "class": int(data["class"]),
            "subject": str(data["subject"]),
            "subject_slug": slugify_subject(str(data["subject"])),
            "chapter_number": int(data["chapter_number"]),
            "chapter_id": str(data["id"]),
            "chapter_title": str(data["chapter_title"]),
            "textbook": str(data["textbook"]),
            "language": str(data["language"]),
            "json_path": rel_path,
            "json_url": json_url,
            "pdf_url": str((data.get("source") or {}).get("pdf_url") or ""),
            "content_version": int(data["content_version"]),
            "status": str(data["status"]),
            "verified": bool(data["verified"]),
            "last_updated": mtime,
        })

    manifest = {
        "repository": "ncert-learning-content",
        "schema_version": "1.0",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_chapters": len(entries),
        "published_chapters": sum(1 for e in entries if e["status"] == "published"),
        "chapters": entries,
    }
    manifest_path = repo_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def github_upsert_file(
    owner_repo: str,
    branch: str,
    remote_path: str,
    content_bytes: bytes,
    message: str,
    token: str,
    allow_overwrite: bool = False,
) -> Dict[str, Any]:
    api_url = f"https://api.github.com/repos/{owner_repo}/contents/{remote_path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "ncert-notes-publisher/1.0",
    }

    existing_sha = None
    get_req = urllib.request.Request(f"{api_url}?ref={branch}", headers=headers, method="GET")
    try:
        with urllib.request.urlopen(get_req, timeout=20) as resp:
            existing = json.loads(resp.read().decode("utf-8"))
            existing_sha = existing.get("sha")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise

    if existing_sha and not allow_overwrite:
        raise FileExistsError(f"Remote file already exists at {remote_path}; pass --allow-overwrite to update.")

    body: Dict[str, Any] = {
        "message": message,
        "content": base64.b64encode(content_bytes).decode("ascii"),
        "branch": branch,
    }
    if existing_sha:
        body["sha"] = existing_sha

    put_req = urllib.request.Request(
        api_url,
        data=json.dumps(body).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="PUT",
    )
    with urllib.request.urlopen(put_req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build manifest & optionally publish ncert-learning-content to GitHub.")
    parser.add_argument("--repo-dir", default="ncert-learning-content")
    parser.add_argument("--books-json", default="app/src/main/assets/books.json")
    parser.add_argument("--raw-base-url", default="")
    parser.add_argument("--rebuild-manifest-only", action="store_true")
    parser.add_argument("--export-catalogue", action="store_true")
    parser.add_argument("--publish-file", help="Relative path inside repo_dir to upload via GitHub REST API (uses GITHUB_TOKEN env var)")
    parser.add_argument("--github-repo", help="GitHub owner/repo, e.g. myuser/ncert-learning-content")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--allow-overwrite", action="store_true")
    args = parser.parse_args()

    repo = Path(args.repo_dir)
    if args.export_catalogue:
        cat = export_textbook_catalogue(Path(args.books_json), repo / "catalogue" / "textbook-index.json")
        print(f"Exported textbook-index.json ({cat['book_count']} books across Classes 1-12).")

    manifest = rebuild_manifest(repo, raw_base_url=args.raw_base_url)
    print(f"Rebuilt manifest.json ({manifest['total_chapters']} total chapters, {manifest['published_chapters']} published).")

    if args.publish_file:
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if not token:
            print("ERROR: Set GITHUB_TOKEN in your environment (never hardcode in APK or code).", file=sys.stderr)
            sys.exit(1)
        if not args.github_repo:
            print("ERROR: Provide --github-repo owner/repo", file=sys.stderr)
            sys.exit(1)
        target = repo / args.publish_file
        if not target.exists():
            print(f"ERROR: Missing local file {target}", file=sys.stderr)
            sys.exit(1)
        github_upsert_file(
            owner_repo=args.github_repo,
            branch=args.branch,
            remote_path=args.publish_file.replace("\\", "/"),
            content_bytes=target.read_bytes(),
            message=f"feat(notes): publish {args.publish_file}",
            token=token,
            allow_overwrite=args.allow_overwrite,
        )
        manifest_path = repo / "manifest.json"
        github_upsert_file(
            owner_repo=args.github_repo,
            branch=args.branch,
            remote_path="manifest.json",
            content_bytes=manifest_path.read_bytes(),
            message="chore(manifest): update manifest.json",
            token=token,
            allow_overwrite=True,
        )
        print(f"Published {args.publish_file} and updated manifest.json on {args.github_repo}@{args.branch}.")


if __name__ == "__main__":
    main()
