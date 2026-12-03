# Handoff: buffett-letters

Last updated: 2026-12-02

## What this project is

A personal project that builds one book-style PDF of Berkshire Hathaway's shareholder letters, 1965 to the latest year, from a single Python script (`build_buffett_book.py`). It is also a test bed: the next goal is to see whether Claude Duet can make Warren Buffett's insights easier to read, for example as an HTML page.

The public repo holds **only the script**, never the letters. See [Copyright decisions](#copyright-decisions).

## Current state

| Item | Status |
| --- | --- |
| Build script | Working. Builds `Berkshire_Letters_1965-2025.pdf`: 61 letters, 1,117 pages, about 10 MB. |
| Coverage | Every year from 1965 to 2025, no gaps. |
| Public repo | Only `build_buffett_book.py`, `requirements.txt`, `README.md`, `.gitignore` and this file. |
| PDFs | Local only: the built book, the 1969–76 source PDF in `old_letters/`, and *Buffett in His Own Words, 1971–2024*. A backup copy is in `../buffett-letters-pdf-backup/`. |

## How to run

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # pypdf 7.2.0, reportlab 5.1.3
.venv/bin/python build_buffett_book.py
```

Downloads are cached in `brk_letters_cache/`, so later runs take a few seconds. Delete the folder to fetch fresh copies.

| Flag | Purpose |
| --- | --- |
| `--base URL` | letters folder URL (default: Berkshire's site) |
| `--cache DIR` | folder for downloaded files |
| `--out PATH` | output PDF path |
| `--old DIR` | folder of PDFs holding earlier letters (default: `old_letters`) |
| `--no-archive` | don't fill missing early years from the Internet Archive |

## Where each year comes from

When two sources have the same year, the first one listed wins.

| Years | Source | How it's handled |
| --- | --- | --- |
| 1977–1997 | berkshirehathaway.com web pages | Converted to text and set in Courier so tables keep their columns (`html_to_text`, `render_text_pdf`). |
| 1998–2025 | berkshirehathaway.com PDFs | Original pages kept (`find_letters`). |
| 1969, 1971–1976 | `old_letters/Buffett-Letters-1969-76.pdf` (local, not in repo) | Split into one letter per year by bookmarks titled like "1972 Letter". If a PDF has no such bookmarks, it is split at pages that open "To the Stockholders of Berkshire" (`find_old_letters`). |
| 1965–1968, 1970 | Internet Archive item `berkshirehathawayannualreports` | Scanned annual reports. Only the letter pages are kept: from "To the Stockholders of" to the page ending in the signature, stopping before the financial statements (`find_archive_letters`, `letter_pages`). |

The 1965–1969 letters are signed by Kenneth V. Chace, and some are co-signed by Malcolm G. Chace, Jr. Buffett signs from 1970 on.

## What the book contains

- a title page that names the sources used and lists any missing years
- a clickable table of contents and a bookmark for every year
- a divider page before each letter. The scanned years say "From the scanned 19xx annual report".
- a footer on every divider and letter page. On the left, "« Contents" jumps to the table of contents. On the right, "Next letter: 19xx »" jumps to the next year's divider page (`nav_footer`).

## Things to know before changing the script

- **Footer placement.** Some original pages have text as low as 18 pt from the bottom edge. The footer is 7 pt type with its baseline 6 pt from the edge (`NAV_SIZE`, `NAV_BASE`), so it clears them. Check rendered pages if you change it.
- **File size.** Stamping the footer leaves each page's content uncompressed, which pushed the book from 10 to 17 MB. `compress_content_streams()` after each stamp fixes that. Keep it.
- **Page boxes.** Pages come in several sizes, and one has an offset media box. The footer uses the visible area (media box inside crop box) of each page, not a fixed letter size.
- **Scanned years.** Letter detection uses OCR text and regexes (`LETTER_START`, `SIGNATURE_END`, `FINANCIALS`). It was checked page by page for 1965–1968 and 1970. If detection fails, the script falls back to the full annual report and says so on the divider page.
- **Cache.** `fetch()` names cached files by the last part of the URL and never caches a ".pdf" URL that didn't return a PDF.
- **pypdf warnings.** The 1969–76 PDF triggers font-parsing warnings, so the script silences pypdf's logger below ERROR.

## Copyright decisions

- The letters are © Berkshire Hathaway Inc. The README has a disclaimer: this is a personal project, it doesn't redistribute the letters, it isn't affiliated with Berkshire, and rights holders can open an issue to have material removed.
- On 2026-12-02 the repo history was rewritten and force-pushed so that **no commit contains a PDF**. `.gitignore` now blocks `*.pdf` and `old_letters/`. Don't commit letter text, built PDFs or source scans.
- GitHub may keep removed commits viewable by their exact ID for a while. GitHub Support can purge them on request.
- The compiler's name was removed from the metadata of *Buffett in His Own Words* before that PDF was taken out of the repo.

## Ideas for next steps

1. **HTML reading page (the Claude Duet test).** Build a reader with per-year navigation, search and theme filters from the local PDFs or the cached letters. Keep any letter text it uses out of the public repo.
2. **Keep the book current.** When Berkshire posts a new letter, rerun the script; it checks for years after the last one on the index page.
3. **Fill-in sources.** If a better copy of the 1970 letter or the 1965–1968 letters turns up, drop it in `old_letters/`, named or bookmarked by year, and it will be used in place of the Internet Archive scan.
