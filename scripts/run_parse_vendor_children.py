import argparse
import os
import sys
import csv
from typing import List, Dict


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Parse all saved vendor child HTMLs into a single CSV")
    parser.add_argument("--vendor-index", default="references/https___www.oryx-embedded.com_benchmark_st_.html", help="Local vendor index HTML (used only to derive vendor name if --vendor not provided)")
    parser.add_argument("--vendor-url", default="https://www.oryx-embedded.com/benchmark/st/", help="Canonical vendor index URL (used to extract child links if needed)")
    parser.add_argument("--html-root", default="htmls", help="Root folder where downloaded HTMLs are stored")
    parser.add_argument("--vendor", default="", help="Vendor slug (e.g., st). If empty, derived from --vendor-url")
    parser.add_argument("--output", default="output/oryx_st_all.csv", help="Aggregated CSV output path")
    args = parser.parse_args(argv)

    # Import helpers from existing scripts
    sys.path.append("scripts")
    try:
        import mvp_crawl_oryx_vendor as crawl
        import mvp_parse_oryx_child as parse
    except Exception as e:
        print(f"Failed to import helper modules: {e}")
        return 2

    vendor = args.vendor.strip() or crawl.derive_vendor_slug(args.vendor_url)
    vendor_dir = os.path.join(args.html_root, vendor)
    if not os.path.isdir(vendor_dir):
        print(f"Vendor directory not found: {vendor_dir}")
        return 1

    # Re-extract the list of child links (to get canonical URLs) from live or local
    # Try local first
    try:
        with open(args.vendor_index, "r", encoding="utf-8", errors="ignore") as f:
            vendor_html = f.read()
    except FileNotFoundError:
        vendor_html = ""

    urls: List[str] = crawl.extract_child_links(vendor_html, args.vendor_url)
    if not urls and crawl.requests is not None:
        try:
            resp = crawl.requests.get(args.vendor_url, timeout=30)
            resp.raise_for_status()
            urls = crawl.extract_child_links(resp.text, args.vendor_url)
        except Exception as e:
            print(f"Warning: failed to fetch live vendor page: {e}")

    # If still no URLs, fall back to enumerating local files
    if not urls:
        urls = []
        for fn in sorted(os.listdir(vendor_dir)):
            if fn.endswith(".html"):
                urls.append(fn)

    all_records: List[Dict[str, str]] = []
    missing = 0
    for url in urls:
        # Compute local path for each URL
        if url.startswith("http"):
            local_name = crawl.url_to_safe_filename(url)
            local_path = os.path.join(vendor_dir, local_name)
            source_url = url
        else:
            # Fallback: treat url as filename
            local_path = os.path.join(vendor_dir, url)
            source_url = ""
        if not os.path.isfile(local_path):
            missing += 1
            continue
        recs = parse.parse_file(local_path, source_url=source_url)
        for r in recs:
            r = dict(r)
            r["vendor"] = vendor
            all_records.append(r)

    if missing:
        print(f"Warning: {missing} files referenced but not found locally.")

    if not all_records:
        print("No records parsed.")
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
