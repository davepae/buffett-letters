#!/usr/bin/env python3
"""
Build one book-style PDF of Berkshire Hathaway's letters to shareholders,
using only the letters Berkshire posts at https://www.berkshirehathaway.com/letters/.

What it makes
  - a simple title page
  - a clickable table of contents, one entry per year
  - each year's letter starting on a new page, in order, behind a divider page
    with the year as its heading
  - PDF bookmarks for every year
Letters Berkshire posts as PDFs (1998 on, where offered) are kept as the
original pages. Letters posted only as web pages are set in a typewriter font
so their tables keep the columns they have on the site.

Setup (once):   python3 -m pip install pypdf reportlab
Run:            python3 build_buffett_book.py
Result:         Berkshire_Letters_<first>-<last>.pdf next to this script,
                plus a brk_letters_cache folder holding every downloaded file
                (delete it to download fresh copies).
"""

import argparse
import datetime as dt
import io
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

try:
    from pypdf import PasswordType, PdfReader, PdfWriter
    from pypdf.annotations import Link
    from pypdf.generic import Fit
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
except ImportError:
    sys.exit("This needs two Python packages. Install them with:\n"
             "    python3 -m pip install pypdf reportlab")

DEFAULT_BASE = "https://www.berkshirehathaway.com/letters/"
UA = "Mozilla/5.0 (personal letters compiler)"
PAGE_W, PAGE_H = letter


# ---------------------------------------------------------------- download
def fetch(url, cache_dir, quiet=False):
    """Download url once, keep it in cache_dir, return bytes or None on 404.

    A .pdf URL that does not hold a PDF (an error page, a cut-off download)
    counts as not found and is never cached.
    """
    name = re.sub(r"[^A-Za-z0-9._-]", "_", urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1]) or "index.html"
    path = cache_dir / name
    want_pdf = name.lower().endswith(".pdf")
    if path.exists() and path.stat().st_size > 0:
        data = path.read_bytes()
        if not want_pdf or data[:5] == b"%PDF-":
            return data
        path.unlink()  # bad cached copy: download it again
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    err = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if want_pdf and data[:5] != b"%PDF-":
                if not quiet:
                    print(f"  {url} did not return a PDF")
                return None
            tmp = path.with_name(path.name + ".part")
            tmp.write_bytes(data)
            tmp.replace(path)  # never leave a half-written file in the cache
            if not quiet:
                print(f"  downloaded {url}")
            time.sleep(0.5)  # be polite to Berkshire's server
            return data
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return None
            err = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = e
        time.sleep(2 * (attempt + 1))
    print(f"  could not download {url}: {err}")
    return None


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href.strip())


def links_in(page_bytes, base_url):
    p = LinkParser()
    p.feed(page_bytes.decode("latin-1"))
    return [urllib.parse.urljoin(base_url, h) for h in p.links]


YEAR_LINK = re.compile(r"/letters/((?:19|20)\d\d)(?:ltr|pdf|htm)?\.(?:html?|pdf)$", re.I)


def find_letters(base, cache):
    """Return {year: (kind, url, bytes)} for every letter on the site."""
    index_url = urllib.parse.urljoin(base, "letters.html")
    index = fetch(index_url, cache)
    if index is None:
        sys.exit(f"Could not read the letters index at {index_url}")

    by_year = {}
    for url in links_in(index, index_url):
        m = YEAR_LINK.search(urllib.parse.urlsplit(url).path)
        if m:
            by_year.setdefault(int(m.group(1)), url)

    # Years after the last one the index lists, if Berkshire has posted them.
    last = max(by_year) if by_year else 2003
    for y in range(last + 1, dt.date.today().year + 1):
        u = urllib.parse.urljoin(base, f"{y}ltr.pdf")
        if fetch(u, cache, quiet=True) is not None:
            by_year[y] = u

    letters = {}
    for year in sorted(by_year):
        url = by_year[year]
        data = fetch(url, cache)
        if data is None:
            print(f"  {year}: not found at {url}")
            continue
        if data[:5] == b"%PDF-":
            letters[year] = ("pdf", url, data)
            continue
        # 1998-2003: the year's page may only offer a choice of PDF or web page.
        text_len = len(re.sub(rb"<[^>]+>|\s+", b"", data))
        if text_len < 4000:
            subs = [u for u in links_in(data, url) if str(year) in u.rsplit("/", 1)[-1]]
            pdfs = [u for u in subs if u.lower().endswith(".pdf")]
            htms = [u for u in subs if re.search(r"\.html?$", u, re.I) and u != url]
            chosen = None
            for u in pdfs:
                d = fetch(u, cache)
                if d and d[:5] == b"%PDF-":
                    chosen = ("pdf", u, d)
                    break
            if not chosen:
                for u in htms:
                    d = fetch(u, cache)
                    if d:
                        chosen = ("html", u, d)
                        break
            if chosen:
                letters[year] = chosen
                continue
        letters[year] = ("html", url, data)
    return letters


# ---------------------------------------------------------------- web page to text
class TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "li",
             "center", "blockquote", "table", "ul", "ol", "hr", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.pre = 0
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.skip = 0  # the body starts even if </head> was never written
        elif tag in ("script", "style", "head"):
            self.skip += 1
        elif tag == "pre":
            self.pre += 1
            self.out.append("\n")
        elif tag in self.BLOCK:
            self.out.append("\n\n" if tag == "p" else "\n")
        elif tag in ("td", "th"):
            self.out.append("  ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
            self.out.append("\n")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self.skip:
            return
        if self.pre:
            self.out.append(data)
        else:
            data = re.sub(r"\s+", " ", data)
            if not self.out or self.out[-1].endswith("\n"):
                data = data.lstrip()  # no stray space at the start of a line
            if data:
                self.out.append(data)


def html_to_text(data):
    raw = data.decode("utf-8") if _is_utf8(data) else data.decode("cp1252", errors="replace")
    p = TextExtractor()
    p.feed(raw)
    text = "".join(p.out).replace("\r\n", "\n").replace("\r", "\n").replace("\t", "        ")
    lines = [ln.rstrip() for ln in text.split("\n")]
    text = "\n".join(lines).strip("\n")
    return re.sub(r"\n{4,}", "\n\n\n", text)


def _is_utf8(b):
    try:
        b.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


FALLBACK = {"−": "-", "‐": "-", "‑": "-", " ": " ", " ": " ",
            "​": "", "﻿": ""}


def safe(s):
    out = []
    for ch in s:
        ch = FALLBACK.get(ch, ch)
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append("?")
    return "".join(out)


def render_text_pdf(text, year):
    """Set a web-page letter in Courier so preformatted tables keep their columns."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle(f"{year} letter")
    font, size, lead = "Courier", 9.2, 11.4
    left, top, bottom = 54, PAGE_H - 54, 54
    max_chars = int((PAGE_W - 2 * left) / (size * 0.6))
    y = top
    page_no = 1

    def footer():
        c.setFont("Helvetica", 8)
        c.drawCentredString(PAGE_W / 2, 30, f"{year} letter, page {page_no}")

    c.setFont(font, size)
    for line in text.split("\n"):
        pieces = [""] if not line else []
        while line:
            if len(line) <= max_chars:
                pieces.append(line)
                break
            cut = line.rfind(" ", 0, max_chars)
            cut = cut if cut > max_chars // 2 else max_chars
            pieces.append(line[:cut].rstrip())
            line = line[cut:].lstrip()
        for piece in pieces:
            if y < bottom:
                footer()
                c.showPage()
                page_no += 1
                c.setFont(font, size)
                y = top
            c.drawString(left, y, safe(piece))
            y -= lead
    footer()
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------- book pages
def divider_page(year, note):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setFont("Times-Bold", 54)
    c.drawCentredString(PAGE_W / 2, PAGE_H * 0.58, str(year))
    c.setFont("Times-Roman", 16)
    c.drawCentredString(PAGE_W / 2, PAGE_H * 0.58 - 36, "Letter to Shareholders")
    if note:
        c.setFont("Times-Italic", 11)
        c.drawCentredString(PAGE_W / 2, PAGE_H * 0.58 - 60, note)
    c.save()
    return buf.getvalue()


def title_page(first, last, missing_early):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setLineWidth(1.2)
    c.line(90, PAGE_H - 250, PAGE_W - 90, PAGE_H - 250)
    c.setFont("Times-Bold", 30)
    c.drawCentredString(PAGE_W / 2, PAGE_H - 300, "Berkshire Hathaway")
    c.setFont("Times-Roman", 22)
    c.drawCentredString(PAGE_W / 2, PAGE_H - 335, "Letters to Shareholders")
    c.setFont("Times-Roman", 18)
    c.drawCentredString(PAGE_W / 2, PAGE_H - 368, f"{first} – {last}")
    c.line(90, PAGE_H - 392, PAGE_W - 90, PAGE_H - 392)
    c.setFont("Times-Italic", 11)
    c.drawCentredString(PAGE_W / 2, 150,
                        f"Compiled {dt.date.today():%B %-d, %Y} from the letters posted at berkshirehathaway.com"
                        if sys.platform != "win32" else
                        f"Compiled {dt.date.today():%B %d, %Y} from the letters posted at berkshirehathaway.com")
    if missing_early:
        c.drawCentredString(PAGE_W / 2, 132, missing_early)
    c.save()
    return buf.getvalue()


TOC_PER_PAGE = 38


def toc_pages(entries, first_page_no):
    """entries: list of (label, page_number). Returns pdf bytes and link rects."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    rects = []
    for start in range(0, len(entries), TOC_PER_PAGE):
        page_idx = start // TOC_PER_PAGE
        c.setFont("Times-Bold", 20)
        c.drawString(90, PAGE_H - 90, "Contents" if page_idx == 0 else "Contents (continued)")
        y = PAGE_H - 130
        for label, pno in entries[start:start + TOC_PER_PAGE]:
            c.setFont("Times-Roman", 12)
            c.drawString(90, y, label)
            c.drawRightString(PAGE_W - 90, y, str(pno))
            lw = c.stringWidth(label, "Times-Roman", 12)
            nw = c.stringWidth(str(pno), "Times-Roman", 12)
            dots_x0, dots_x1 = 90 + lw + 8, PAGE_W - 90 - nw - 8
            c.setFont("Times-Roman", 9)
            dot_w = c.stringWidth(". ", "Times-Roman", 9)
            if dots_x1 > dots_x0:
                c.drawString(dots_x0, y, ". " * int((dots_x1 - dots_x0) / dot_w))
            rects.append((first_page_no - 1 + page_idx, (86, y - 4, PAGE_W - 86, y + 12), pno))
            y -= 16.5
        c.showPage()
    c.save()
    return buf.getvalue(), rects


def open_pdf(data):
    """Read PDF bytes, unlocking owner-password-only files; raise if unusable."""
    r = PdfReader(io.BytesIO(data))
    if r.is_encrypted and r.decrypt("") == PasswordType.NOT_DECRYPTED:
        raise ValueError("the PDF is password protected")
    if len(r.pages) == 0:
        raise ValueError("the PDF has no pages")
    return r


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=DEFAULT_BASE, help="letters folder URL (default: Berkshire's site)")
    ap.add_argument("--cache", default=None, help="folder for downloaded files")
    ap.add_argument("--out", default=None, help="output PDF path")
    args = ap.parse_args()

    here = Path(__file__).resolve().parent
    cache = Path(args.cache) if args.cache else here / "brk_letters_cache"
    cache.mkdir(parents=True, exist_ok=True)
    base = args.base if args.base.endswith("/") else args.base + "/"

    print("Finding letters ...")
    letters = find_letters(base, cache)
    if not letters:
        sys.exit("No letters found.")
    years = sorted(letters)
    missing = [y for y in range(years[0], years[-1] + 1) if y not in letters]

    print("Preparing each year ...")
    # bodies[y] = (opened PdfReader, page count, note). Every letter is opened
    # and unlocked here, so a bad file is skipped before the page plan is made.
    bodies, problems = {}, []
    for y in years:
        kind, url, data = letters[y]
        try:
            if kind == "pdf":
                r = open_pdf(data)
                note = "original PDF"
            else:
                text = html_to_text(data)
                if len(text) < 2000:
                    problems.append(f"{y}: the web page held very little text ({url})")
                r = open_pdf(render_text_pdf(text, y))
                note = "web page, set in type"
            bodies[y] = (r, len(r.pages), note)
        except Exception as e:  # keep going; report at the end
            problems.append(f"{y}: could not use {url} ({e})")

    years = [y for y in years if y in bodies]
    if not years:
        sys.exit("None of the letters could be used:\n  " + "\n  ".join(problems))
    early_note = ("Berkshire's site posts letters from 1977 on; 1965–1976 are not included."
                  if years[0] >= 1977 else "")

    # Page plan: title (1), contents, then for each year a divider + the letter.
    n_toc = -(-len(years) // TOC_PER_PAGE)
    page = 1 + n_toc + 1
    entries, starts = [], {}
    for y in years:
        starts[y] = page
        entries.append((f"{y}", page))
        page += 1 + bodies[y][1]

    toc_bytes, rects = toc_pages(entries, first_page_no=2)

    w = PdfWriter()
    for part in (title_page(years[0], years[-1], early_note), toc_bytes):
        for p in PdfReader(io.BytesIO(part)).pages:
            w.add_page(p)
    for y in years:
        for p in PdfReader(io.BytesIO(divider_page(y, ""))).pages:
            w.add_page(p)
        for p in bodies[y][0].pages:
            w.add_page(p)

    w.add_outline_item(title="Title page", page_number=0)
    w.add_outline_item(title="Contents", page_number=1)
    for y in years:
        w.add_outline_item(title=str(y), page_number=starts[y] - 1)
    for toc_page_index, rect, target_page_no in rects:
        w.add_annotation(page_number=toc_page_index,
                         annotation=Link(rect=rect, target_page_index=target_page_no - 1, fit=Fit.fit()))
    w.add_metadata({"/Title": f"Berkshire Hathaway Letters to Shareholders {years[0]}-{years[-1]}",
                    "/Author": "Berkshire Hathaway Inc."})
    w.page_mode = "/UseOutlines"
    w.compress_identical_objects()  # shared fonts and images stored once

    out = Path(args.out) if args.out else here / f"Berkshire_Letters_{years[0]}-{years[-1]}.pdf"
    with open(out, "wb") as f:
        w.write(f)

    print(f"\nDone: {out}  ({len(w.pages)} pages, {len(years)} letters, {years[0]}-{years[-1]})")
    for y in years:
        print(f"  {y}: {bodies[y][1]:>3} pages, {bodies[y][2]}")
    if missing:
        print("Years with no letter found: " + ", ".join(map(str, missing)))
    for p in problems:
        print("Problem: " + p)


if __name__ == "__main__":
    main()
