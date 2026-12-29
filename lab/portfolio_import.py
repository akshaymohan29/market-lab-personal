"""On-device recognition and position-based parsing of a holdings screenshot."""
import json
import os
import re
import subprocess
import sys
import threading
from decimal import Decimal
from pathlib import Path

from sm import data_control as DC

MAX_IMAGE = 12 * 1024 * 1024
SOURCE = Path(__file__).resolve().parents[1] / "macos" / "PortfolioOCR.swift"
OCR_LOCK = threading.Lock()
NUMBER = r"[+-]?(?:\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
SHARES = re.compile(rf"({NUMBER})\s*(?:shares?|units?)\b", re.I)
AVERAGE = re.compile(rf"\b(?:avg\.?|average)\s*[₹·]?\s*({NUMBER})(?![\d,.])", re.I)


def clean(text):
    return text.replace("−", "-").replace("–", "-").replace("\u00a0", " ")


def amount(text):
    text = clean(text).strip().replace(" ", "")
    # Vision can read the rupee glyph as a middle dot. Only accept it as a
    # currency prefix, where it cannot be confused with a decimal separator.
    text = re.sub(r"^([+-]?)[₹·]", r"\1", text)
    return text.replace(",", "") if re.fullmatch(NUMBER, text) else None


def _run_ocr(data):
    if sys.platform != "darwin":
        raise ValueError("Screenshot recognition uses Apple Vision on macOS. You can still import a CSV or add holdings manually.")
    cache = DC.DATA / "portfolio-ocr"
    cache.mkdir(parents=True, exist_ok=True)
    binary = cache / "vision"
    # Keep the Upstox token and other application secrets out of the OCR subprocess.
    env = {key: os.environ[key] for key in ("HOME", "TMPDIR", "DEVELOPER_DIR") if key in os.environ}
    env["PATH"] = "/usr/bin:/bin"
    if not OCR_LOCK.acquire(blocking=False):
        raise RuntimeError("Another screenshot is being read. Try again when it finishes.")
    try:
        if not binary.is_file() or binary.stat().st_mtime_ns < SOURCE.stat().st_mtime_ns:
            temporary = cache / "vision.build"
            build = subprocess.run(["/usr/bin/swiftc", "-module-cache-path", str(cache / "modules"),
                                    str(SOURCE), "-o", str(temporary)], capture_output=True, env=env, timeout=55)
            if build.returncode:
                raise ValueError("Apple Vision helper could not compile. Check Xcode Command Line Tools or use CSV import.")
            temporary.replace(binary)
        result = subprocess.run([str(binary)], input=data, capture_output=True, env=env, timeout=30)
        if result.returncode == 2:
            raise ValueError("Use a single PNG or JPEG under 25 megapixels.")
        if result.returncode:
            raise ValueError("Apple Vision could not read this image. Try a clean screenshot or CSV.")
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise ValueError("Screenshot recognition timed out. Try a smaller crop or CSV.") from None
    finally:
        OCR_LOCK.release()


def normal_name(name):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\blimited\b|\bltd\b", "", name.lower()))


def symbol_suggestions():
    try:
        catalog = json.loads((DC.DATA / "classification.json").read_text())
    except (OSError, ValueError):
        return {}
    candidates = {}
    for sym, info in catalog.items():
        if isinstance(info, dict):
            for name in (sym, info.get("name") or sym):
                candidates.setdefault(normal_name(name), set()).add(sym)
    return {name: next(iter(matches)) for name, matches in candidates.items() if len(matches) == 1}


def _without_rupee_digit(text):
    # Vision sometimes joins the rupee sign to the following digits as a 7.
    # A literal leading 7 remains valid unless independent amounts disprove it.
    match = re.fullmatch(r"([+-]?)7(\d[\d,.]*)", text.replace(" ", ""))
    return amount(match[1] + match[2]) if match else None


def _checked_amounts(upper, invested, shares, average):
    """Cross-check the three right-hand columns before accepting OCR repairs."""
    if len(upper) != 3:
        return None, average, []
    first, profit, value = (n["text"] for n in upper)
    price, pnl, total = amount(first), amount(profit), amount(value)
    # Only consider a dollar glyph here, in the screenshot's rupee price column.
    candidate = amount(first[1:]) if first.startswith("$") else price
    if not candidate or not pnl or shares <= 0:
        return None, average, []
    mark = Decimal(candidate) * shares
    tolerance = Decimal("0.005") * shares + Decimal("0.05")
    cost = Decimal(average) * shares if average else None
    if total is None:
        # A damaged last column is safe to ignore only if both other checks agree.
        if (price and cost is not None and invested and
                abs(cost - Decimal(invested)) <= tolerance and
                abs(mark - Decimal(invested) - Decimal(pnl)) <= Decimal("0.05")):
            return price, average, ["Check the price. The row value was hard to read."]
        return None, average, []
    if abs(mark - Decimal(total)) > Decimal("0.05"):
        return price, average, ["Price × shares differs from the displayed row value."]
    warning = ["Check the currency sign against the image."] if price is None else []
    if cost is not None and abs(cost + Decimal(pnl) - Decimal(total)) > tolerance:
        fixed_pnl = _without_rupee_digit(profit)
        fixed_average = _without_rupee_digit(average)
        if (fixed_pnl and abs(cost + Decimal(fixed_pnl) - Decimal(total)) <= tolerance
                and (not invested or abs(cost - Decimal(invested)) <= tolerance)):
            warning.append("Check the return. Its currency sign was read as a digit.")
        elif (fixed_average and invested
              and abs(Decimal(fixed_average) * shares - Decimal(invested)) <= tolerance
              and abs(Decimal(invested) + Decimal(pnl) - Decimal(total)) <= Decimal("0.05")):
            average = fixed_average
            warning.append("Verify the average. Its currency sign was read as a digit.")
        else:
            average = None
            warning.append("The average cost conflicts with the displayed value and return. Enter the average shown in the screenshot.")
    return candidate, average, warning


def parse(observations, symbols=None):
    """Assemble a Groww-style table from coordinates, even without a repeated header."""
    symbols = symbol_suggestions() if symbols is None else symbols
    nodes = []
    for item in observations:
        x, y, w, h = item["box"]
        # Vision can also mistake the rupee glyph for a hryvnia glyph.
        t = clean(item["text"]).replace("₴", "₹")
        nodes.append({"x": x, "y": y + h / 2, "h": h, "text": t, "confidence": item["confidence"]})
    nodes.sort(key=lambda node: (node["y"], node["x"]))
    count = next((int(match[1]) for n in nodes
                  if (match := re.search(r"\bholdings\s*\(\s*(\d{1,3})\s*\)", n["text"], re.I))), None)
    rows = []
    for anchor in nodes:
        if anchor["x"] >= .47 or not (qty := SHARES.search(anchor["text"])):
            continue
        y, height = anchor["y"], anchor["h"]
        near = lambda node, center: abs(node["y"] - center) <= max(.003, .65 * height)
        details = " ".join(n["text"] for n in sorted(nodes, key=lambda n: n["x"])
                           if n["x"] < .48 and near(n, y))
        avg = AVERAGE.search(details)
        names = [n for n in nodes if n["x"] < .37 and
                 .55 * height < y - n["y"] < max(.042, 3 * height) and
                 re.search(r"[A-Za-z]", n["text"]) and not SHARES.search(n["text"])]
        title = names[-1] if names else None
        name_y = title["y"] if title else y - 1.7 * height
        name_nodes = sorted((n for n in names if near(n, name_y)), key=lambda n: n["x"])
        name = " ".join(n["text"] for n in name_nodes)
        upper = sorted((n for n in nodes if n["x"] > .43 and near(n, name_y)
                        and re.search(r"\d", n["text"]) and "%" not in n["text"]),
                       key=lambda n: n["x"])
        lower = [amount(n["text"]) for n in nodes if n["x"] > .75 and near(n, y)
                 and amount(n["text"]) is not None]
        quantity = amount(qty[1])
        average = amount(avg[1]) if avg else None
        price, average, warning = _checked_amounts(
            upper, lower[0] if len(lower) == 1 else None, Decimal(quantity), average)
        if not name or average is None or price is None:
            warning.append("Some fields could not be read.")
        if min(n["confidence"] for n in [anchor, *name_nodes, *upper]) < .7:
            warning.append("Check the text against the image.")
        rows.append({"name": name, "symbol": symbols.get(normal_name(name), ""),
                     "quantity": quantity, "average": average, "price": price,
                     "image_y": name_y if title else y, "warnings": warning})
    return {"expected_count": count, "rows": rows}


def read_image(data):
    if not data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        raise ValueError("Choose a PNG or JPEG screenshot.")
    return parse(_run_ocr(data))
