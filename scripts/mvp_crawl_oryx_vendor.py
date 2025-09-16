import argparse
import os
import re
import sys
from urllib.parse import urljoin, urlparse

try:
    import requests
except Exception:
    requests = None


INDEX_DEFAULT_PATH = "references/https___www.oryx-embedded.com_benchmark_st_.html"
INDEX_DEFAULT_URL = "https://www.oryx-embedded.com/benchmark/st/"


def url_to_safe_filename(url: str) -> str:
    """Convert a URL into a deterministic local filename similar to references/*.

    Example:
      https://www.oryx-embedded.com/benchmark/st/crypto-stm32f1 ->
      https___www.oryx-embedded.com_benchmark_st_crypto-stm32f1.html
    """
    parsed = urlparse(url)
    scheme_host = f"{parsed.scheme}___{parsed.netloc}"
    path = parsed.path.lstrip("/")
    if not path:
        path = "index"
    name = f"{scheme_host}_{path}"
    if not name.endswith(".html"):
        name += ".html"
    # Replace any remaining risky chars
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name


def derive_vendor_slug(source_url: str) -> str:
    """Derive the vendor (e.g., 'st') from the source URL path.
    Uses the last non-empty path segment.
    """
    p = urlparse(source_url)
    parts = [seg for seg in p.path.split("/") if seg]
    return parts[-1] if parts else "st"


def extract_child_links(html: str, base_url: str) -> list[str]:
    """Extract child benchmark links for a given vendor page.

    Matches links that look like benchmark/<vendor>/crypto-... possibly with or without .html
    Returns absolute URLs (deduplicated, original order preserved as best effort).
    """
    # Build a vendor-agnostic regex by peeking vendor from base_url
    vendor = derive_vendor_slug(base_url)
    # Accept href variants with optional leading slash and optional .html
    pattern = rf"[\"']\/?benchmark/{re.escape(vendor)}/crypto-[A-Za-z0-9_-]+(?:\.html)?[\"']"
    matches = re.findall(pattern, html, flags=re.IGNORECASE)

    # Clean quotes, resolve to absolute using site root (ignore <base> tags)
    parsed_base = urlparse(base_url)
    site_root = f"{parsed_base.scheme}://{parsed_base.netloc}/"
    abs_urls = []
    seen = set()
    for m in matches:
        href = m.strip("'\"")
        # If href is already absolute, keep it; otherwise resolve from site root
        if bool(urlparse(href).netloc):
            abs_url = href
        else:
            abs_url = urljoin(site_root, href.lstrip("/"))
        if abs_url not in seen:
            seen.add(abs_url)
            abs_urls.append(abs_url)
    return abs_urls


def download_and_save(url: str, out_dir: str, timeout: float = 30.0) -> tuple[str, bool, str]:
    """Download URL and save under out_dir using safe filename.

    Returns (filepath, success, error_msg).
    """
    if requests is None:
        return "", False, "requests library not available"
    try:
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
    except Exception as e:
        return "", False, str(e)

    os.makedirs(out_dir, exist_ok=True)
    filename = url_to_safe_filename(url)
    path = os.path.join(out_dir, filename)
    try:
        with open(path, "wb") as f:
            f.write(resp.content)
    except Exception as e:
        return path, False, str(e)
    return path, True, ""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="MVP crawler for Oryx vendor child benchmark pages")
    parser.add_argument("--input", default=INDEX_DEFAULT_PATH, help="Path to local vendor index HTML file")
    parser.add_argument("--source-url", default=INDEX_DEFAULT_URL, help="Canonical vendor index URL (used to resolve relative links)")
    parser.add_argument("--outdir", default="htmls", help="Root folder to store downloaded HTMLs")
    parser.add_argument("--vendor", default="", help="Vendor slug (e.g., st). If empty, derived from --source-url")
    parser.add_argument("--max", type=int, default=0, help="Optional max number of child pages to fetch (0 = no limit)")
    args = parser.parse_args(argv)

    # Read local HTML
    try:
        with open(args.input, "r", encoding="utf-8", errors="ignore") as f:
            html = f.read()
    except FileNotFoundError:
        print(f"Input file not found: {args.input}", file=sys.stderr)
        return 2

    vendor = args.vendor.strip() or derive_vendor_slug(args.source_url)
    child_links = extract_child_links(html, args.source_url)
    if not child_links:
        # Fallback: fetch live vendor index if available
        if requests is None:
            print("No child links in local HTML, and requests not available to fetch live page.")
            return 0
        try:
            resp = requests.get(args.source_url, timeout=30)
            resp.raise_for_status()
            live_html = resp.text
            child_links = extract_child_links(live_html, args.source_url)
        except Exception as e:
            print(f"Failed to fetch live vendor page: {e}")
            return 0
        if not child_links:
            print("No child links found after fetching live vendor page.")
            return 0

    vendor_dir = os.path.join(args.outdir, vendor)
    print(f"Discovered {len(child_links)} child links. Saving to {vendor_dir} ...")

    # Optionally limit number for MVP/test purposes
    to_fetch = child_links[: args.max or None]

    ok = 0
    for i, url in enumerate(to_fetch, 1):
        path, success, err = download_and_save(url, vendor_dir)
        if success:
            ok += 1
            print(f"[{i}/{len(to_fetch)}] Saved: {path}")
        else:
            print(f"[{i}/{len(to_fetch)}] Failed: {url} -> {err}", file=sys.stderr)

    print(f"Done. {ok}/{len(to_fetch)} saved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
