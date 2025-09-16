import argparse
import os
import re
import csv
from urllib.parse import urljoin, urlparse
from typing import List, Dict


MASTER_DEFAULT_PATH = "references/https___www.oryx-embedded.com_benchmark_.html"
MASTER_DEFAULT_URL = "https://www.oryx-embedded.com/benchmark/"


def extract_vendor_links(html: str, base_url: str) -> List[str]:
    """Extract vendor page links from the master benchmark page.

    Matches links like benchmark/<vendor>/ possibly with or without leading slash.
    Returns absolute URLs (deduped, order preserved best-effort).
    """
    pattern = r"[\"']\/?benchmark/[A-Za-z0-9_-]+\/[\"']"
    matches = re.findall(pattern, html, flags=re.IGNORECASE)

    parsed_base = urlparse(base_url)
    site_root = f"{parsed_base.scheme}://{parsed_base.netloc}/"
    out: List[str] = []
    seen = set()
    for m in matches:
        href = m.strip("'\"")
        # Make absolute from site root
        if bool(urlparse(href).netloc):
            abs_url = href
        else:
            abs_url = urljoin(site_root, href.lstrip("/"))
        # Normalize to ensure trailing slash
        if not abs_url.endswith("/"):
            abs_url = abs_url + "/"
        if abs_url not in seen:
            seen.add(abs_url)
            out.append(abs_url)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Crawl all vendors from master benchmark page and produce combined CSV")
    parser.add_argument("--master-input", default=MASTER_DEFAULT_PATH, help="Path to local master index HTML file")
    parser.add_argument("--master-url", default=MASTER_DEFAULT_URL, help="Master index URL (used for fallback & resolution)")
    parser.add_argument("--html-root", default="htmls", help="Root folder where vendor HTMLs are stored")
    parser.add_argument("--output", default="output/oryx_all_vendors.csv", help="Combined CSV output path")
    parser.add_argument("--max-vendors", type=int, default=0, help="Optional limit on number of vendors to crawl (0 = all)")
    parser.add_argument("--max-per-vendor", type=int, default=0, help="Optional limit on number of child pages per vendor (0 = all)")
    args = parser.parse_args()

    # Import helpers
    import mvp_crawl_oryx_vendor as vendor
    import mvp_parse_oryx_child as parse

    # Load master HTML, fallback to live fetch
    html = ""
    try:
        with open(args.master_input, "r", encoding="utf-8", errors="ignore") as f:
            html = f.read()
    except FileNotFoundError:
        pass

    if not html and vendor.requests is not None:
        try:
            r = vendor.requests.get(args.master_url, timeout=30)
            r.raise_for_status()
            html = r.text
        except Exception:
            html = ""

    if not html:
        print("Unable to load master page HTML (local or live).")
        return 1

    vendor_urls = extract_vendor_links(html, args.master_url)
    if not vendor_urls:
        print("No vendor links found on master page.")
        return 0

    # Optional limit
    if args.max_vendors:
        vendor_urls = vendor_urls[: args.max_vendors]

    all_records: List[Dict[str, str]] = []

    for vurl in vendor_urls:
        vslug = vendor.derive_vendor_slug(vurl)
        vdir = os.path.join(args.html_root, vslug)

        # Discover child links for this vendor
        v_html = ""
        # Try local vendor page (if previously saved under references with a predictable name)
        # Not required; we will fetch live page using vendor.requests
        if vendor.requests is not None:
            try:
                r = vendor.requests.get(vurl, timeout=30)
                r.raise_for_status()
                v_html = r.text
            except Exception:
                v_html = ""
        child_links = vendor.extract_child_links(v_html, vurl) if v_html else []
        if not child_links:
            print(f"No child links found for vendor {vslug} ({vurl}). Skipping.")
            continue

        # Limit per vendor
        to_fetch = child_links[: args.max_per_vendor or None]
        print(f"Vendor {vslug}: {len(child_links)} links; fetching {len(to_fetch)} ...")

        # Download children
        for i, url in enumerate(to_fetch, 1):
            _, ok, err = vendor.download_and_save(url, vdir)
            if not ok:
                print(f"  [{i}/{len(to_fetch)}] Download failed: {url} -> {err}")
            else:
                print(f"  [{i}/{len(to_fetch)}] Saved: {vendor.url_to_safe_filename(url)}")

        # Parse each saved file
        for url in to_fetch:
            local_name = vendor.url_to_safe_filename(url)
            local_path = os.path.join(vdir, local_name)
            if not os.path.isfile(local_path):
                continue
            recs = parse.parse_file(local_path, source_url=url)
            for r in recs:
                r = dict(r)
                r["vendor"] = vslug
                all_records.append(r)

    if not all_records:
        print("No records parsed from any vendor.")
        return 0

    # Write CSV with vendor column
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    fieldnames = [
        "vendor",
        "source_url",
        "mcu_name",
        "mcu_freq_mhz",
        "category",
        "algorithm",
        "operation",
        "implementation",
        "value",
        "unit",
    ]
    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in all_records:
            writer.writerow({k: r.get(k, "") for k in fieldnames})

    print(f"Wrote {len(all_records)} rows to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
