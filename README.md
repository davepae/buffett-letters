# Buffett Letters

Builds one book-style PDF of Berkshire Hathaway's letters to shareholders, 1965 to the latest year.

**[Download the latest build: Berkshire_Letters_1965-2025.pdf](Berkshire_Letters_1965-2025.pdf)**

**[Buffett in His Own Words, 1971–2024](Buffett_In_His_Own_Words_1971-2024.pdf)**: a companion volume of 685 passages from the letters where Buffett tells a story or speaks personally. It covers the people he admired, how deals came together, the mistakes he owned up to, his parables and humor, and his thinking on character, luck, family, giving and America. Every passage is quoted exactly, arranged by year, and indexed by theme.

## Disclaimer

This is a personal project. I made it to test whether Claude Duet can make Warren Buffett's insights easier to read, for example as an HTML page. It is not meant to republish or redistribute the letters. Berkshire Hathaway posts them for free at [berkshirehathaway.com/letters](https://www.berkshirehathaway.com/letters/letters.html), so please read them there.

The letters are © Berkshire Hathaway Inc. This project is not affiliated with or endorsed by Berkshire Hathaway or Warren Buffett. If you hold rights to any of this material and want it removed, please open an issue.

## What it makes

- a simple title page that names the sources used
- a clickable table of contents with one entry per year
- each year's letter starting on a new page behind a divider page, in order
- PDF bookmarks for every year
- a footer on every letter page with links to jump back to the contents (« Contents) or ahead to the next year's letter (Next letter: 1978 »)

## Where the letters come from

If more than one source has a year, the first one in this list is used.

1. **Berkshire's site** (<https://www.berkshirehathaway.com/letters/>), 1977 on. Letters Berkshire posts as PDFs (from 1998 on, where offered) keep their original pages. Letters posted only as web pages are set in a typewriter font, so their tables keep the same columns they have on the site.
2. **PDFs in `old_letters/`**, such as a compilation of the 1969–1976 letters. Each file is split into one letter per year using its bookmarks (titles like "1972 Letter"). A file without bookmarks is split at each page that starts "To the Stockholders of Berkshire…". The repo includes `Buffett-Letters-1969-76.pdf`; add your own files alongside it.
3. **The Internet Archive**, for any year from 1965 that is still missing. The script downloads the scanned annual report from the [`berkshirehathawayannualreports`](https://archive.org/details/berkshirehathawayannualreports) item and keeps only the letter: from "To the Stockholders of" through the signature. In the current build this fills 1965–1968 and 1970.

The 1965–1969 letters are signed by Kenneth V. Chace, Berkshire's president at the time, and some are co-signed by Malcolm G. Chace, Jr., its chairman. Buffett signs from 1970 on.

## Usage

```sh
python3 -m pip install -r requirements.txt
python3 build_buffett_book.py
```

The output is `Berkshire_Letters_<first>-<last>.pdf`, saved next to the script. Every downloaded file is kept in `brk_letters_cache/`. Delete that folder to download fresh copies.

Options:

| Flag | Purpose |
| --- | --- |
| `--base URL` | letters folder URL (default: Berkshire's site) |
| `--cache DIR` | folder for downloaded files |
| `--out PATH` | output PDF path |
| `--old DIR` | folder of PDFs holding earlier letters (default: `old_letters`) |
| `--no-archive` | don't fill missing early years from the Internet Archive |
