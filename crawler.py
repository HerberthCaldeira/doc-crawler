"""Crawl documentation sites and save each page as Markdown for later AI analysis."""
import json
import re
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse

import click
from bs4 import BeautifulSoup
from markdownify import markdownify
from playwright.sync_api import sync_playwright

MANIFEST_NAME = "_manifest.jsonl"
INDEX_NAME = "_index.md"
HISTORY_NAME = "_history.log"

CONTENT_SELECTORS = ["main", "article", "[role=main]", "#content", ".content", "body"]
STRIP_SELECTORS = ["script", "style", "nav", "header", "footer", "aside", "noscript"]


def normalize_url(url: str) -> str:
    parsed = urlparse(url)
    return urlunparse(parsed._replace(fragment="", query=parsed.query))


def is_relevant(url: str, root_netloc: str, root_path_prefix: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    if parsed.netloc != root_netloc:
        return False
    return parsed.path.startswith(root_path_prefix)


def url_to_filepath(url: str, output_dir: Path) -> Path:
    parsed = urlparse(url)
    domain = re.sub(r"[^a-zA-Z0-9.\-]", "_", parsed.netloc)
    path = parsed.path.strip("/")
    if not path:
        path = "index"
    elif path.endswith("/"):
        path = path + "index"
    path = re.sub(r"\.(html?|php|aspx?)$", "", path, flags=re.IGNORECASE)
    safe_path = re.sub(r"[^a-zA-Z0-9/_\-.]", "_", path)
    return output_dir / domain / f"{safe_path}.md"


def extract_content_html(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else ""

    for selector in STRIP_SELECTORS:
        for tag in soup.select(selector):
            tag.decompose()

    content_node = None
    for selector in CONTENT_SELECTORS:
        node = soup.select_one(selector)
        if node is not None:
            content_node = node
            break
    if content_node is None:
        content_node = soup

    return title, str(content_node)


def extract_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        absolute = urljoin(base_url, a["href"])
        links.append(normalize_url(absolute))
    return links


def load_manifest(output_dir: Path) -> dict[str, dict]:
    manifest_path = output_dir / MANIFEST_NAME
    if not manifest_path.exists():
        return {}
    pages_by_url: dict[str, dict] = {}
    with manifest_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            pages_by_url[entry["url"]] = entry
    return pages_by_url


def crawl_site(
    start_url: str,
    output_dir: Path,
    max_depth: int,
    max_pages: int,
    delay: float,
    page,
    known_pages: dict[str, dict],
) -> tuple[list[tuple[str, str, Path, list[str]]], int]:
    """Crawl a single start URL. Returns (newly fetched pages, count of cache-skipped pages)."""
    root_url = normalize_url(start_url)
    root_parsed = urlparse(root_url)
    root_netloc = root_parsed.netloc
    root_path_prefix = root_parsed.path if root_parsed.path.endswith("/") else root_parsed.path.rsplit("/", 1)[0] + "/"

    visited: set[str] = set()
    queue: deque[tuple[str, int]] = deque([(root_url, 0)])
    crawled_pages: list[tuple[str, str, Path, list[str]]] = []
    fetched_count = 0
    skipped_count = 0

    while queue and fetched_count < max_pages:
        current_url, depth = queue.popleft()
        if current_url in visited:
            continue
        visited.add(current_url)

        cached = known_pages.get(current_url)
        if cached is not None:
            skipped_count += 1
            click.echo(f"[cached, skip] depth={depth} {current_url}")
            if depth < max_depth:
                for link in cached.get("links", []):
                    if link not in visited and is_relevant(link, root_netloc, root_path_prefix):
                        queue.append((link, depth + 1))
            continue

        fetched_count += 1
        click.echo(f"[{fetched_count}/{max_pages}] depth={depth} {current_url}")
        try:
            page.goto(current_url, wait_until="networkidle", timeout=30000)
        except Exception as exc:
            click.echo(f"  failed to load: {exc}")
            continue

        html = page.content()
        title, content_html = extract_content_html(html)
        markdown = markdownify(content_html, heading_style="ATX")

        filepath = url_to_filepath(current_url, output_dir)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        header = f"# {title}\n\nSource: {current_url}\n\n" if title else f"Source: {current_url}\n\n"
        filepath.write_text(header + markdown, encoding="utf-8")
        page_links = extract_links(html, current_url)
        crawled_pages.append((title, current_url, filepath, page_links))

        if depth < max_depth:
            for link in page_links:
                if link not in visited and is_relevant(link, root_netloc, root_path_prefix):
                    queue.append((link, depth + 1))

        time.sleep(delay)

    return crawled_pages, skipped_count


def save_results(
    output_dir: Path,
    root_url: str,
    max_depth: int,
    max_pages: int,
    crawled_pages: list[tuple[str, str, Path, list[str]]],
    skipped_count: int,
    known_pages: dict[str, dict],
) -> None:
    crawled_at = datetime.now(timezone.utc).isoformat()
    manifest_path = output_dir / MANIFEST_NAME
    with manifest_path.open("a", encoding="utf-8") as f:
        for title, page_url, filepath, page_links in crawled_pages:
            entry = {
                "url": page_url,
                "title": title,
                "path": str(filepath.relative_to(output_dir)),
                "crawled_at": crawled_at,
                "links": page_links,
            }
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            known_pages[page_url] = entry

    history_path = output_dir / HISTORY_NAME
    with history_path.open("a", encoding="utf-8") as f:
        f.write(
            f"{crawled_at} start_url={root_url} max_depth={max_depth} max_pages={max_pages} "
            f"pages_fetched={len(crawled_pages)} pages_skipped_cached={skipped_count}\n"
        )


def rebuild_index(output_dir: Path) -> None:
    """Regenerate the cumulative index from the full manifest history (dedup by URL, latest crawl wins)."""
    pages_by_url = load_manifest(output_dir)
    if not pages_by_url:
        return

    index_lines = ["# Index\n"]
    for entry in sorted(pages_by_url.values(), key=lambda e: e["path"]):
        label = entry["title"] or entry["url"]
        index_lines.append(f"- [{label}]({entry['path']}) — {entry['url']} (crawled {entry['crawled_at']})")
    (output_dir / INDEX_NAME).write_text("\n".join(index_lines), encoding="utf-8")


@click.command()
@click.argument("url", required=False)
@click.option("--input-file", "-i", "input_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="Arquivo de texto com uma URL por linha. Use no lugar de URL para crawlear varias URLs.")
@click.option("--output", "-o", default="output", help="Output directory for markdown files.")
@click.option("--max-depth", default=3, show_default=True, help="Maximum link depth to follow from the start URL.")
@click.option("--max-pages", default=200, show_default=True, help="Maximum number of pages to crawl per URL.")
@click.option("--delay", default=0.5, show_default=True, help="Delay in seconds between page loads.")
def crawl(url: str | None, input_file: str | None, output: str, max_depth: int, max_pages: int, delay: float):
    """Crawl URL (or every URL listed in --input-file) and save relevant linked pages as Markdown under OUTPUT."""
    if input_file and url:
        raise click.UsageError("Use URL ou --input-file, nao os dois.")
    if not input_file and not url:
        raise click.UsageError("Informe uma URL ou --input-file com a lista de URLs.")

    if input_file:
        lines = Path(input_file).read_text(encoding="utf-8").splitlines()
        urls = [line.strip() for line in lines if line.strip()]
        if not urls:
            raise click.UsageError(f"{input_file} nao contem nenhuma URL.")
    else:
        urls = [url]

    output_dir = Path(output)
    output_dir.mkdir(parents=True, exist_ok=True)
    known_pages = load_manifest(output_dir)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()

        for site_url in urls:
            click.echo(f"== Crawling {site_url} ==")
            crawled_pages, skipped_count = crawl_site(
                site_url, output_dir, max_depth, max_pages, delay, page, known_pages
            )
            save_results(
                output_dir, normalize_url(site_url), max_depth, max_pages, crawled_pages, skipped_count, known_pages
            )
            click.echo(f"   {len(crawled_pages)} new pages fetched, {skipped_count} already-known pages skipped.")

        browser.close()

    rebuild_index(output_dir)
    click.echo(f"Done. Saved to {output_dir}/ (total history: see {INDEX_NAME})")


if __name__ == "__main__":
    crawl()
