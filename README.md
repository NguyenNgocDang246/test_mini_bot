# OptiBot Mini-Clone

Scrapes every article from support.optisigns.com, converts it to clean Markdown, and keeps a
Gemini **File Search** store in sync with it every day. Ask questions with `scripts/ask.py`.

**Daily job logs:** [GitHub Actions runs](https://github.com/NguyenNgocDang246/test_mini_bot/actions/workflows/daily.yml).
Each run shows `added / updated / skipped` in its summary and keeps `job.log` + `run_summary.json` as an artifact.

## Setup
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (if blocked: Set-ExecutionPolicy -Scope Process RemoteSigned)
                                # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.sample .env             # then put your Gemini key in GEMINI_API_KEY
```

## Run locally
```bash
python main.py --scrape-only    # only write data/articles/<id>-<slug>.md
python main.py                  # scrape + upload the delta to the store
python scripts/ask.py "How do I add a YouTube video?"
pytest -q                       # 32 tests, no network
```
Small test run (5 articles, separate store): bash `MAX_ARTICLES=5 STORE_NAME=my-test python main.py`;
PowerShell `$env:MAX_ARTICLES=5; $env:STORE_NAME="my-test"; python main.py; Remove-Item Env:MAX_ARTICLES, Env:STORE_NAME`.
Docker (runs once, exits 0):
```bash
docker build -t optibot-job .
docker run --rm -e API_KEY=<gemini-key> optibot-job
```

## How it works
- **Scrape:** Zendesk Help Center API (`/api/v2/help_center/en-us/articles.json`), all pages, drafts skipped
  → 399 articles. The API returns only the article body, so there is no nav/ads to strip.
- **Clean:** BeautifulSoup + markdownify. ATX headings, fenced code blocks, links kept as-is; images kept
  (also inside tables); embedded videos become `Video: <url>` links; in-page `#anchor` targets are kept as
  `<a id="...">` so table-of-contents links still work. Each file starts with `# Title` and `Article URL: ...`,
  which the bot quotes as its citation. `data/articles/` in this repo holds a 40-article sample.
- **Chunking:** whitespace chunker, **400 tokens per chunk, 40 overlap**. Articles are short and split by
  headings; ~400 tokens holds one or two sections, so retrieval returns the relevant steps rather than a whole
  article, and the overlap keeps a step that straddles a boundary readable. Full run: 399 files, ~1,143 chunks
  (estimated locally, the API doesn't report chunk counts).
- **Delta detection:** each document in the store carries `article_id` + a SHA-256 of its Markdown as
  metadata. Every run lists the store and compares: new id → **added**, different hash → **updated** (upload
  new, then delete old), same hash → **skipped**, id no longer on the site → **deleted**. The store is the
  only state, so the job runs anywhere with no volume or database.
- **Daily job:** `.github/workflows/daily.yml` builds the Docker image and runs it every day at 02:00 UTC
  (plus a manual "Run workflow" button) on GitHub's cloud runners. The key comes from the `GEMINI_API_KEY`
  repository secret. Logs and artifacts are visible to any signed-in GitHub user.

## Assistant
System prompt (verbatim) in `prompts/system_prompt.txt`. The assistant is `scripts/ask.py`: that prompt plus
the `file_search` tool pointed at the store, called through the API; the sanity check below was run with it.
Unlike OpenAI's Playground, Gemini has no UI for attaching a File Search store to an assistant, so the
assistant lives in code instead of AI Studio.

![Assistant answering "How do I add a YouTube video?"](docs/screenshot.png)

## Notes
- Answers use `gemini-2.5-flash` (set `GEMINI_MODEL` to change it); newer models were often overloaded (503) on the free tier.
- GitHub pauses scheduled workflows after 60 days without repo activity; re-enable it in the Actions tab.
