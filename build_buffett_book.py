#!/usr/bin/env python3
"""
Build one book-style PDF of Berkshire Hathaway's letters to shareholders,
1965 to the latest year.

Where each letter comes from, in this order (an earlier source wins):
  1. Berkshire's site, https://www.berkshirehathaway.com/letters/ (1977 on).
  2. PDFs you put in the old_letters folder next to this script, such as a
     compilation of the 1969-1976 letters. Each file is split into one letter
     per year using its bookmarks (titles like "1972 Letter"); a file without
     bookmarks is split where a page starts "To the Stockholders of ...".
  3. For any year from 1965 still missing: the scanned annual reports in the
     Internet Archive item "berkshirehathawayannualreports". Only the letter
     pages are kept, from "To the Stockholders of" through the signature.
     Skip this with --no-archive.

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
import logging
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


def title_page(first, last, notes):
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
    for i, line in enumerate(notes):
        c.drawCentredString(PAGE_W / 2, 150 - 18 * i, line)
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


NAV_SIZE, NAV_BASE, NAV_MARGIN = 7, 6, 36  # font size, baseline and side margin, in points
_nav_cache = {}


def visible_box(page):
    """(x0, y0, x1, y1) of the part of a page a reader shows: mediabox within cropbox."""
    mb, cb = page.mediabox, page.cropbox
    return (max(float(mb.left), float(cb.left)), max(float(mb.bottom), float(cb.bottom)),
            min(float(mb.right), float(cb.right)), min(float(mb.top), float(cb.top)))


def nav_footer(page, next_year):
    """Stamp a footer line on page: "« Contents" on the left, "Next letter: <year> »"
    on the right. Returns the two link rects (contents, next or None)."""
    if page.get("/Rotate", 0):
        page.transfer_rotation_to_content()
    x0, y0, x1, y1 = visible_box(page)
    left = "« Contents"
    right = f"Next letter: {next_year} »" if next_year else "End of the letters"
    key = (round(x0), round(y0), round(x1), round(y1), right)
    if key not in _nav_cache:
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(x1, y1))
        c.setFont("Helvetica", NAV_SIZE)
        c.setFillGray(0.35)
        c.drawString(x0 + NAV_MARGIN, y0 + NAV_BASE, left)
        c.drawRightString(x1 - NAV_MARGIN, y0 + NAV_BASE, right)
        c.save()
        _nav_cache[key] = PdfReader(io.BytesIO(buf.getvalue())).pages[0]
    page.merge_page(_nav_cache[key])

    def rect(x_start, text):
        w = c_width(text)
        return (x_start - 3, y0 + NAV_BASE - 3, x_start + w + 3, y0 + NAV_BASE + NAV_SIZE + 2)

    contents_rect = rect(x0 + NAV_MARGIN, left)
    next_rect = rect(x1 - NAV_MARGIN - c_width(right), right) if next_year else None
    return contents_rect, next_rect


def c_width(text):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    return stringWidth(text, "Helvetica", NAV_SIZE)


def open_pdf(data):
    """Read PDF bytes, unlocking owner-password-only files; raise if unusable."""
    r = PdfReader(io.BytesIO(data))
    if r.is_encrypted and r.decrypt("") == PasswordType.NOT_DECRYPTED:
        raise ValueError("the PDF is password protected")
    if len(r.pages) == 0:
        raise ValueError("the PDF has no pages")
    return r


# ---------------------------------------------------------------- before 1977
FIRST_YEAR = 1965  # Buffett took control of Berkshire in 1965
LETTER_BOOKMARK = re.compile(r"\b((?:19|20)\d\d)\s+Letter\b", re.I)
LETTER_START = re.compile(r"To the Stockholders of\s+Berkshire")
SIGNATURE_END = re.compile(r"(Chairman of the Board|President)\s*\d{0,3}\s*$")
FINANCIALS = re.compile(r"CONSOLIDATED|BALANCE SHEET|FINANCIAL STATEMENTS|ACCOUNTANTS", re.I)
IA_ITEM = "berkshirehathawayannualreports"


def pages_to_pdf(reader, indexes):
    w = PdfWriter()
    for i in indexes:
        w.add_page(reader.pages[i])
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def page_texts(reader):
    out = []
    for p in reader.pages:
        try:
            out.append(p.extract_text() or "")
        except Exception:
            out.append("")
    return out


def bookmark_starts(reader):
    """{year: first page} from bookmarks titled like "1972 Letter"."""
    starts = {}

    def walk(items):
        for it in items:
            if isinstance(it, list):
                walk(it)
                continue
            m = LETTER_BOOKMARK.search(getattr(it, "title", "") or "")
            if not m:
                continue
            try:
                page = reader.get_destination_page_number(it)
            except Exception:
                page = None
            if page is not None:
                starts.setdefault(int(m.group(1)), page)

    try:
        walk(reader.outline)
    except Exception:
        pass
    return starts


def text_starts(reader):
    """{year: first page} for pages that open a letter, when there are no bookmarks.
    The year is the one the page mentions most."""
    starts = {}
    for i, t in enumerate(page_texts(reader)):
        if LETTER_START.search(t[:600]):
            years = re.findall(r"\b(19[6-9]\d|20[0-4]\d)\b", t)
            if years:
                y = int(max(set(years), key=years.count))
                starts.setdefault(y, i)
    return starts


def find_old_letters(folder):
    """Split each PDF in folder into one letter per year: {year: (pdf bytes, file name)}."""
    found = {}
    if not folder.is_dir():
        return found
    for path in sorted(folder.glob("*.pdf")):
        try:
            r = open_pdf(path.read_bytes())
        except Exception as e:
            print(f"  skipping {path.name} ({e})")
            continue
        starts = bookmark_starts(r) or text_starts(r)
        if not starts:
            print(f"  {path.name}: found no letters (no year bookmarks or 'To the Stockholders' pages)")
            continue
        order = sorted(starts.items(), key=lambda kv: kv[1])
        bounds = [p for _, p in order] + [len(r.pages)]
        for (year, first), nxt in zip(order, bounds[1:]):
            if nxt > first and year not in found:
                found[year] = (pages_to_pdf(r, range(first, nxt)), path.name)
        print(f"  {path.name}: " + ", ".join(f"{y} ({len(range(p, n))} pp.)"
                                             for (y, p), n in zip(order, bounds[1:]) if n > p))
    return found


def letter_pages(reader):
    """Pages of a scanned annual report that hold the letter, or None if not found.
    From the page with "To the Stockholders of Berkshire" through the page that
    ends in the signature, stopping before the financial statements regardless."""
    texts = page_texts(reader)
    start = next((i for i, t in enumerate(texts) if LETTER_START.search(t)), None)
    if start is None:
        return None
    end = start
    for i in range(start, len(texts)):
        if i > start and FINANCIALS.search(texts[i][:200]):
            break
        end = i
        if SIGNATURE_END.search(texts[i].strip()[-80:]):
            break
    return list(range(start, end + 1))


def find_archive_letters(years, cache, ia_base):
    """Letters cut from the Internet Archive's scanned annual reports:
    {year: (pdf bytes, url, whole_report)}."""
    meta = fetch(f"{ia_base}/metadata/{IA_ITEM}", cache, quiet=True)
    try:
        import json
        files = [f.get("name", "") for f in json.loads(meta.decode("utf-8")).get("files", [])]
    except Exception:
        print("  could not read the Internet Archive's file list; skipping it")
        return {}
    found = {}
    for year in years:
        names = [n for n in files if re.fullmatch(rf"berkshire(?:hathaway)?{year}(?:_text)?\.pdf", n, re.I)]
        names.sort(key=lambda n: not n.lower().endswith("_text.pdf"))  # searchable copy first
        for name in names:
            url = f"{ia_base}/download/{IA_ITEM}/{urllib.parse.quote(name)}"
            data = fetch(url, cache)
            if not data:
                continue
            try:
                r = open_pdf(data)
            except Exception:
                continue
            pages = letter_pages(r)
            if pages:
                found[year] = (pages_to_pdf(r, pages), url, False)
            else:
                print(f"  {year}: could not find the letter inside {name}; using the whole report")
                found[year] = (data, url, True)
            break
        else:
            print(f"  {year}: no annual report in the Internet Archive item")
    return found


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=DEFAULT_BASE, help="letters folder URL (default: Berkshire's site)")
    ap.add_argument("--cache", default=None, help="folder for downloaded files")
    ap.add_argument("--out", default=None, help="output PDF path")
    ap.add_argument("--old", default=None,
                    help="folder of PDFs holding earlier letters (default: old_letters next to this script)")
    ap.add_argument("--no-archive", action="store_true",
                    help="don't fill missing early years from the Internet Archive's scanned annual reports")
    ap.add_argument("--ia-base", default="https://archive.org", help=argparse.SUPPRESS)
    args = ap.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # font-parsing chatter from old PDFs

    here = Path(__file__).resolve().parent
    cache = Path(args.cache) if args.cache else here / "brk_letters_cache"
    cache.mkdir(parents=True, exist_ok=True)
    base = args.base if args.base.endswith("/") else args.base + "/"
    old_dir = Path(args.old) if args.old else here / "old_letters"

    # letters[y] = (kind, source, data, note for the summary, note for the divider page)
    print("Finding letters on Berkshire's site ...")
    letters = {y: (kind, url, data, "original PDF" if kind == "pdf" else "web page, set in type", "")
               for y, (kind, url, data) in find_letters(base, cache).items()}
    sources = ["berkshirehathaway.com"] if letters else []

    print(f"Reading earlier letters in {old_dir} ...")
    for y, (data, name) in find_old_letters(old_dir).items():
        if y not in letters:
            letters[y] = ("pdf", name, data, f"from {name}", "")
            if name not in sources:
                sources.append(name)

    if not args.no_archive:
        last = max(letters) if letters else dt.date.today().year - 1
        wanted = [y for y in range(FIRST_YEAR, last + 1) if y not in letters]
        if wanted:
            print("Getting " + ", ".join(map(str, wanted)) + " from the Internet Archive ...")
            for y, (data, url, whole) in find_archive_letters(wanted, cache, args.ia_base.rstrip("/")).items():
                what = "full annual report" if whole else "letter pages"
                letters[y] = ("pdf", url, data, f"{what}, scanned (Internet Archive)",
                              f"From the scanned {y} annual report" if not whole
                              else f"The full scanned {y} annual report")
                if "the Internet Archive" not in sources:
                    sources.append("the Internet Archive")

    if not letters:
        sys.exit("No letters found.")
    years = sorted(letters)

    print("Preparing each year ...")
    # bodies[y] = (opened PdfReader, page count, note, divider note). Every letter
    # is opened and unlocked here, so a bad file is skipped before the page plan is made.
    bodies, problems = {}, []
    for y in years:
        kind, url, data, note, divider = letters[y]
        try:
            if kind == "pdf":
                r = open_pdf(data)
            else:
                text = html_to_text(data)
                if len(text) < 2000:
                    problems.append(f"{y}: the web page held very little text ({url})")
                r = open_pdf(render_text_pdf(text, y))
            bodies[y] = (r, len(r.pages), note, divider)
        except Exception as e:  # keep going; report at the end
            problems.append(f"{y}: could not use {url} ({e})")

    years = [y for y in years if y in bodies]
    if not years:
        sys.exit("None of the letters could be used:\n  " + "\n  ".join(problems))
    missing = [y for y in range(years[0], years[-1] + 1) if y not in bodies]
    today = dt.date.today()
    title_notes = [f"Compiled {today:%B} {today.day}, {today.year} from "
                   + (" and ".join(sources) if len(sources) < 3
                      else ", ".join(sources[:-1]) + " and " + sources[-1])]
    if missing:
        title_notes.append("No letter found for " + ", ".join(map(str, missing)) + ".")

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
    for part in (title_page(years[0], years[-1], title_notes), toc_bytes):
        for p in PdfReader(io.BytesIO(part)).pages:
            w.add_page(p)
    # Every divider and letter page gets a footer linking to the contents and
    # to the next letter's divider page.
    nav_links = []  # (page index, rect, target page index)
    for i, y in enumerate(years):
        nxt = years[i + 1] if i + 1 < len(years) else None
        pages = list(PdfReader(io.BytesIO(divider_page(y, bodies[y][3]))).pages) + list(bodies[y][0].pages)
        for p in pages:
            wp = w.add_page(p)
            contents_rect, next_rect = nav_footer(wp, nxt)
            wp.compress_content_streams()  # merging leaves the page's drawing uncompressed
            nav_links.append((len(w.pages) - 1, contents_rect, 1))
            if next_rect:
                nav_links.append((len(w.pages) - 1, next_rect, starts[nxt] - 1))

    w.add_outline_item(title="Title page", page_number=0)
    w.add_outline_item(title="Contents", page_number=1)
    for y in years:
        w.add_outline_item(title=str(y), page_number=starts[y] - 1)
    for toc_page_index, rect, target_page_no in rects:
        w.add_annotation(page_number=toc_page_index,
                         annotation=Link(rect=rect, target_page_index=target_page_no - 1, fit=Fit.fit()))
    for page_index, rect, target in nav_links:
        w.add_annotation(page_number=page_index,
                         annotation=Link(rect=rect, target_page_index=target, fit=Fit.fit()))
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
