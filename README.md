# Buffett Letters

Builds one book-style PDF of Berkshire Hathaway's letters to shareholders, using only the letters Berkshire posts at <https://www.berkshirehathaway.com/letters/>.

**[Download the latest build: Berkshire_Letters_1977-2025.pdf](Berkshire_Letters_1977-2025.pdf)**

## What it makes

- a simple title page
- a clickable table of contents with one entry per year
- each year's letter starting on a new page behind a divider page, in order
- PDF bookmarks for every year

Letters that Berkshire posts as PDFs (from 1998 on, where offered) keep their original pages. Letters posted only as web pages are set in a typewriter font, so their tables keep the same columns they have on the site.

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

The letters are © Berkshire Hathaway Inc.
