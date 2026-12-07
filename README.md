# grok-brief

Turn a link, a file or a paragraph of piped text into a **brief from Grok**:
a two-sentence TL;DR, the few points that actually matter, and topic tags —
in markdown for a human or JSON for a script.

One small Python CLI, standard library only. No SDK, no dependencies, nothing
to sign up for beyond an xAI API key.

```
$ grok-brief https://example.com/report

# Q3 traffic report

> **TL;DR**: Traffic fell 12% in March after the paid-search budget was cut,
> while organic signups rose 4% on the same period.

## Key points
1. Sessions dropped 12% month over month, the first decline in eight quarters.
2. Organic signups grew 4%, now 31% of new accounts.
3. The team will restore half the search budget in April.

## Tags
`analytics` `growth` `quarterly`

---
*Source: https://example.com/report · 1,240 words · ~6 min read · model `grok-4.7`*
```

## Features

- **Any input**: a URL, a local `.html`/`.md`/`.txt` file, stdin, or literal text.
- **Readable text extraction**: drops scripts, styles, navigation and other
  chrome, and prefers the page's `<article>` / `<main>` when it holds the prose.
- **Structured output**: the model is asked for JSON, and the answer is parsed
  into a TL;DR, key points and tags. A plain-text answer is still used rather
  than thrown away.
- **Markdown or JSON** output, to stdout or `--out` a file.
- **`--dry-run`**: see exactly what would be sent, and spend no tokens.
- **No dependencies**: `urllib`, `html.parser`, `argparse`, `unittest`.
- **Tested**: 83 unit tests, no network, no API key required.

## Install

Python 3.9 or newer.

```bash
git clone https://github.com/nohhj1541/grok-brief.git
cd grok-brief
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
```

Or run it without installing:

```bash
python3 -m grok_brief --help
```

## Quickstart

1. Create an API key in the [xAI console](https://console.x.ai).
2. Make it available:

   ```bash
   export XAI_API_KEY="xai-..."
   ```

   `GROK_API_KEY` works too, and a `.env` file in the working directory is read
   automatically (see `.env.example`).
3. Brief something:

   ```bash
   grok-brief https://example.com/interesting-article
   ```

## Usage

```
grok-brief [SOURCE] [options]
```

`SOURCE` is a URL, a file path, `-` for stdin, or plain text. With no argument
the text is read from stdin.

| Option | Default | What it does |
| --- | --- | --- |
| `-f, --format {markdown,json}` | `markdown` | Output format |
| `-m, --model MODEL` | `grok-4.7` | Grok model name |
| `-n, --points N` | `4` | Maximum number of key points |
| `--lang LANG` | the document's language | Output language, e.g. `en`, `ko`, `ja` |
| `--max-chars N` | `20000` | Truncate the document to N characters |
| `--timeout SECONDS` | `90` | API timeout |
| `--dry-run` | off | Extract and preview the request, no API call |
| `-o, --out PATH` | stdout | Write the brief to a file |
| `--version` | | Print the version |

### Examples

```bash
# A web page, in Korean
grok-brief https://example.com/news --lang ko

# A saved article, as JSON for another tool
grok-brief ./saved/article.html --format json | jq '.brief.key_points'

# Piped text
pbpaste | grok-brief - -n 3

# Literal text, no API call: shows the extracted text and the request
grok-brief --text "Short paragraph to check the prompt." --dry-run
```

### JSON output

```json
{
  "source": {
    "kind": "url",
    "ref": "https://example.com/report",
    "title": "Q3 traffic report",
    "chars": 7412,
    "words": 1240,
    "reading_minutes": 6
  },
  "model": "grok-4.7",
  "brief": {
    "tldr": "Traffic fell 12% in March after the paid-search budget was cut.",
    "key_points": ["Sessions dropped 12% month over month.", "Organic signups grew 4%."],
    "tags": ["analytics", "growth"]
  },
  "parsed": true,
  "usage": { "prompt_tokens": 1820, "completion_tokens": 140, "total_tokens": 1960 }
}
```

`parsed` is `false` when the model answered in prose instead of JSON; the answer
is then kept as the TL;DR so nothing is lost.

## How it works

1. **Fetch** — `fetch_url` (or `read_path`) downloads the page with a short
   timeout, a size cap and charset detection, so the rest of the tool only sees
   text.
2. **Extract** — a `html.parser` walk keeps paragraphs and headings, drops
   skipped elements, and picks the largest `<article>` / `<main>` when it covers
   most of the page.
3. **Ask** — one `POST https://api.x.ai/v1/chat/completions` with a fixed system
   message and a JSON-shaped request; the answer is parsed into a `Brief`.

## As a library

```python
from grok_brief.extract import readable
from grok_brief.fetch import fetch_url
from grok_brief.grok import summarize
from grok_brief.models import Document

page = fetch_url("https://example.com/report")
title, text = readable(page.body, page.content_type)
document = Document(kind="url", ref=page.url, title=title, text=text)

completion = summarize(document, points=3, lang="en")
print(completion.brief.tldr)
print(*completion.brief.key_points, sep="\n")
```

## Development

```bash
python3 -m unittest discover -s tests -t . -v
```

The tests cover the extractor, the fetch layer (faked `urlopen`), prompt
building, tolerant JSON parsing, API error mapping, rendering and the CLI. They
never touch the network or need a key.

```
grok_brief/
  cli.py        argument parsing, input selection, exit codes
  fetch.py      HTTP download, charset detection, file reading
  extract.py    HTML → readable text
  grok.py       xAI client, prompt, JSON parsing, error messages
  models.py     Document, Brief, BriefResult
  render.py     markdown and JSON output
  config.py     minimal .env support
tests/
```

## Design notes

- **Small on purpose.** Readability engines are large and full of rules; this
  one is a few hundred lines you can read in one sitting and predict.
- **The model is told to use only the document.** No background knowledge, no
  invented numbers.
- **Failures are loud and specific.** A 400 or 401 says the key is the
  problem, a 404 says the model name is, a 429 says rate limit — instead of a
  stack trace.
- **Only chat completions is used**, the OpenAI-compatible endpoint. Newer Grok
  integrations may prefer the Responses API; swapping the request in `grok.py`
  is a small, local change.
- **Model names move.** The default is a starting point, not a promise; pass
  `--model` with any name from `GET https://api.x.ai/v1/models`.

## Privacy

The extracted text of whatever you brief is sent to xAI's API to be summarised.
Nothing is stored by this tool. Do not point it at pages you would not send to
that API.

## License

MIT — see [LICENSE](LICENSE).
