Project: Oryx Benchmark Crawler and Parser

Overview
- Goal: Crawl Oryx Embedded MCU crypto benchmark pages, save HTML snapshots, and parse them into normalized CSV files for analysis.
- Input: Either the live website (via requests) or local HTML snapshots under `references/`.
- Output: CSV files under `output/` with a consistent schema (including a `vendor` column).

Repository Structure
- `scripts/`
  - `mvp_parse_oryx_child.py`: Parse a single child benchmark page (e.g., crypto-stm32f1.html) to CSV.
  - `mvp_crawl_oryx_vendor.py`: Discover, download, and save all child benchmark pages for a given vendor into `htmls/<vendor>/`.
  - `run_parse_vendor_children.py`: Parse all saved child pages for one vendor and aggregate into a single CSV (adds `vendor`).
  - `mvp_crawl_all_vendors.py`: Crawl the master page to discover vendors, fetch all their child pages, parse everything, and produce one combined CSV (adds `vendor`).
- `references/`: Example saved HTML for the master page and one vendor page (useful for offline/testing).
- `htmls/`: Download cache of HTML snapshots grouped by vendor (created when crawling).
- `output/`: Generated CSVs (created by parser scripts).
- `.venv/`: Optional local Python virtual environment (not required if you prefer your own environment).
- `requirements.txt`: Minimal dependencies to recreate the environment.

CSV Schema
- Columns (in order):
  - `vendor`: Vendor slug derived from URL (e.g., `st`, `nxp`).
  - `source_url`: Canonical Oryx page URL for the child page.
  - `mcu_name`: MCU model inferred from page header or table ID.
  - `mcu_freq_mhz`: Frequency in MHz (if available in header).
  - `category`: One of `cipher`, `aead`, `hash`, `signature`, `ec_signature`, `key_exchange`, `ec_key_exchange`.
  - `algorithm`: Algorithm label as shown in the table.
  - `operation`: e.g., `encryption`, `decryption`, `speed`, `generation`, `verification`, `public key generation`, `shared secret computation`.
  - `implementation`: `SW`, `HW`, `HW+SW`, or blank when not specified.
  - `value`: Numeric value extracted from the cell (blank if not parsable).
  - `unit`: `MB/s` for symmetric/hash; `ms` for signature/key exchange.

Set Up
1) Create and activate a virtual environment (optional):
   - `python3 -m venv .venv`
   - `source .venv/bin/activate`
2) Install dependencies:
   - `pip install -r requirements.txt`

Typical Workflows

Single Vendor — Crawl and Parse
- Crawl all child pages for ST and save to `htmls/st/`:
  - `.venv/bin/python scripts/mvp_crawl_oryx_vendor.py --source-url https://www.oryx-embedded.com/benchmark/st/ --outdir htmls --max 0`
- Parse all saved ST pages and write a single CSV with vendor column:
  - `.venv/bin/python scripts/run_parse_vendor_children.py --vendor-url https://www.oryx-embedded.com/benchmark/st/ --html-root htmls --output output/oryx_st_all_with_vendor.csv`

All Vendors — One Pass Crawl and Parse
- Discover all vendor pages from the master page, fetch each vendor’s child pages, and aggregate all rows into a single CSV:
  - `.venv/bin/python scripts/mvp_crawl_all_vendors.py --master-url https://www.oryx-embedded.com/benchmark/ --html-root htmls --output output/oryx_all_vendors_with_vendor.csv`
- Throttling options:
  - `--max-vendors N` to limit vendors processed.
  - `--max-per-vendor N` to limit child pages per vendor.

Parsing a Single Child Page to CSV
- Use when you already have one child page saved or want to parse directly from a downloaded `htmls/<vendor>/*.html` file:
  - `.venv/bin/python scripts/mvp_parse_oryx_child.py --input htmls/st/https___www.oryx-embedded.com_benchmark_st_crypto-stm32f1.html --source-url https://www.oryx-embedded.com/benchmark/st/crypto-stm32f1.html --output output/oryx_stm32f1.csv`

Filename Scheme
- Saved child pages use a safe, deterministic filename similar to `references/*`:
  - Example: `https://www.oryx-embedded.com/benchmark/st/crypto-stm32f1.html`
  - Saved as: `htmls/st/https___www.oryx-embedded.com_benchmark_st_crypto-stm32f1.html`

Notes and Limitations
- HTML parsing uses regex and simple tag stripping for speed; it’s resilient to minor changes but not a full HTML parser.
- If the local master/vendor snapshots in `references/` don’t contain link lists, scripts can fetch live pages via `requests`.
- Some table cells (especially `HW` columns) may be blank on the site; the parser records empty string values in such cases.
- Re-running crawls overwrites previously saved HTML snapshots with the latest fetched version.

Troubleshooting
- Missing `requests`: `pip install -r requirements.txt`.
- Network blocked: Use the snapshots in `references/` for testing parsing, or enable network to crawl.
- Permission denied writing `output/`: Ensure the folder exists or let the script create it; run from a location with write access.

