import argparse
import csv
import os
import re
from typing import List, Dict, Tuple


# Generic frequency pattern seen across vendors (e.g., "@ 120 MHz")
FREQ_RE = re.compile(r"@\s*([0-9.]+)\s*MHz", re.IGNORECASE)

# Match tables like id="STM32F107-cipherAlgos-Table"
TABLE_ID_RE = re.compile(
    r'id\s*=\s*"([A-Za-z0-9_-]+)-(cipherAlgos|aeadAlgos|hashAlgos|signatureAlgos|ecSignatureAlgos|keyExchangeAlgos|ecKeyExchangeAlgos)-Table"'
)


def extract_text(tag_html: str) -> str:
    """Remove HTML tags and collapse whitespace."""
    # Remove tags
    txt = re.sub(r"<[^>]+>", " ", tag_html)
    # Unescape HTML entities minimally
    txt = txt.replace("&nbsp;", " ")
    # Collapse whitespace
    return re.sub(r"\s+", " ", txt).strip()


def parse_mcu_info(html: str) -> Tuple[str, float]:
    """Infer MCU name from first table id and frequency from any '@ xx MHz' occurrence."""
    mcu = ""
    freq = float("nan")

    # Prefer MCU name from first table id since it is consistent across vendors
    m_table = TABLE_ID_RE.search(html)
    if m_table:
        mcu = m_table.group(1)

    # Extract frequency if present anywhere in the document
    m_freq = FREQ_RE.search(html)
    if m_freq:
        try:
            freq = float(m_freq.group(1))
        except ValueError:
            freq = float("nan")

    return mcu, freq


def find_tables(html: str) -> List[Dict]:
    tables = []
    for m in TABLE_ID_RE.finditer(html):
        mcu_name = m.group(1)
        section = m.group(2)
        table_id = f"{mcu_name}-{section}-Table"
        # locate table block
        start = html.rfind("<table", 0, m.start())
        # Ensure we find the opening <table with the matching id; otherwise start at m.start()
        tidx = html.find(table_id, start if start != -1 else m.start())
        if tidx == -1:
            continue
        tstart = html.rfind("<table", 0, tidx)
        if tstart == -1:
            tstart = html.rfind("<table", 0, m.start())
        if tstart == -1:
            tstart = m.start()
        tend = html.find("</table>", tidx)
        if tend == -1:
            continue
        table_html = html[tstart:tend + len("</table>")]
        tables.append({
            "mcu": mcu_name,
            "section": section,
            "id": table_id,
            "html": table_html,
        })
    return tables


def parse_table_headers(table_html: str) -> List[Tuple[str, str]]:
    """
    Return a list of (operation, implementation) for data columns.
    Skips the first header which is 'Algorithm'.
    Example th innerHTML: 'Encryption<br><span>(Software)</span>' -> ("encryption", "SW")
    """
    # Extract thead row THs
    thead_match = re.search(r"<thead>.*?<tr>(.*?)</tr>.*?</thead>", table_html, re.DOTALL | re.IGNORECASE)
    cols: List[Tuple[str, str]] = []
    if not thead_match:
        return cols
    row_html = thead_match.group(1)
    ths = re.findall(r"<th[^>]*>(.*?)</th>", row_html, re.DOTALL | re.IGNORECASE)
    # Skip first 'Algorithm'
    for th_html in ths[1:]:
        full_text = extract_text(th_html)
        # full_text might be like 'Encryption (Software)'
        op = full_text
        impl = ""
        m = re.search(r"^(.*?)(?:\(([^)]+)\))?$", full_text)
        if m:
            op = m.group(1).strip()
            impl = (m.group(2) or "").strip()
        # Normalize
        op_norm = op.lower()
        impl_norm = impl.lower()
        if impl_norm in ("software", "sw"):
            impl_code = "SW"
        elif impl_norm in ("hardware", "hw"):
            impl_code = "HW"
        elif "hardware" in impl_norm and "software" in impl_norm:
            impl_code = "HW+SW"
        else:
            impl_code = impl.upper() if impl else ""
        cols.append((op_norm, impl_code))
    return cols


def parse_table_rows(table_html: str) -> List[Tuple[str, List[str]]]:
    """
    Parse tbody rows: returns list of (algorithm, [cell_texts]).
    """
    tbody_match = re.search(r"<tbody>(.*?)</tbody>", table_html, re.DOTALL | re.IGNORECASE)
    if not tbody_match:
        return []
    tbody_html = tbody_match.group(1)
    rows = []
    for tr in re.findall(r"<tr>(.*?)</tr>", tbody_html, re.DOTALL | re.IGNORECASE):
        # Algorithm in <th> ... </th>
        alg_match = re.search(r"<th[^>]*>(.*?)</th>", tr, re.DOTALL | re.IGNORECASE)
        if not alg_match:
            continue
        alg = extract_text(alg_match.group(1))
        # Data cells
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.DOTALL | re.IGNORECASE)
        cell_texts = [extract_text(td) for td in tds]
        rows.append((alg, cell_texts))
    return rows


def default_unit_for_section(section: str) -> str:
    if section in ("cipherAlgos", "aeadAlgos", "hashAlgos"):
        return "MB/s"
    # signature/key exchange use milliseconds
    return "ms"


def category_for_section(section: str) -> str:
    mapping = {
        "cipherAlgos": "cipher",
        "aeadAlgos": "aead",
        "hashAlgos": "hash",
        "signatureAlgos": "signature",
        "ecSignatureAlgos": "ec_signature",
        "keyExchangeAlgos": "key_exchange",
        "ecKeyExchangeAlgos": "ec_key_exchange",
    }
    return mapping.get(section, section)


def parse_value_number(text: str) -> float:
    # text like '0.302 MB/s' or '244.8 ms'
    m = re.search(r"([-+]?[0-9]*\.?[0-9]+)", text)
    if not m:
        return float("nan")
    try:
        return float(m.group(1))
    except ValueError:
        return float("nan")


def parse_file(input_path: str, source_url: str = "") -> List[Dict[str, str]]:
    with open(input_path, "r", encoding="utf-8", errors="ignore") as f:
        html = f.read()

    mcu_name, mcu_freq = parse_mcu_info(html)
    records: List[Dict[str, str]] = []
    # Derive vendor from source_url pattern like .../benchmark/<vendor>/...
    vendor = ""
    m_vendor = re.search(r"/benchmark/([A-Za-z0-9_-]+)/", source_url)
    if m_vendor:
        vendor = m_vendor.group(1)
    tables = find_tables(html)
    for t in tables:
        section = t["section"]
        category = category_for_section(section)
        unit = default_unit_for_section(section)
        headers = parse_table_headers(t["html"])  # list of (operation, implementation)
        rows = parse_table_rows(t["html"])       # list of (algorithm, [cell_texts])

        for alg, cells in rows:
            for idx, cell in enumerate(cells):
                op = headers[idx][0] if idx < len(headers) else ""
                impl = headers[idx][1] if idx < len(headers) else ""
                # Normalize operation labels
                if op == "speed":
                    op_norm = "speed"
                elif op == "encryption":
                    op_norm = "encryption"
                elif op == "decryption":
                    op_norm = "decryption"
                elif op == "generation":
                    op_norm = "generation"
                elif op == "verification":
                    op_norm = "verification"
                else:
                    op_norm = op or "value"

                value_num = parse_value_number(cell)

                rec = {
                    "vendor": vendor,
                    "source_url": source_url or input_path,
                    "mcu_name": mcu_name,
                    "mcu_freq_mhz": ("%g" % mcu_freq) if mcu_freq == mcu_freq else "",  # NaN check
                    "category": category,
                    "algorithm": alg,
                    "operation": op_norm,
                    "implementation": impl or "",
                    "value": ("%g" % value_num) if value_num == value_num else "",  # NaN check
                    "unit": unit,
                }
                records.append(rec)

    return records


def write_csv(records: List[Dict[str, str]], output_path: str) -> None:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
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
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in records:
            writer.writerow(r)


def main():
    parser = argparse.ArgumentParser(description="Parse Oryx STM32 child benchmark HTML to CSV")
    parser.add_argument("--input", required=False, default="references/https___www.oryx-embedded.com_benchmark_st_crypto-stm32f1.html", help="Path to input HTML file")
    parser.add_argument("--source-url", required=False, default="https://www.oryx-embedded.com/benchmark/st/crypto-stm32f1", help="Canonical source URL")
    parser.add_argument("--output", required=False, default="output/oryx_stm32f1.csv", help="Path to output CSV file")
    args = parser.parse_args()

    recs = parse_file(args.input, args.source_url)
    write_csv(recs, args.output)
    print(f"Wrote {len(recs)} rows to {args.output}")


if __name__ == "__main__":
    main()
