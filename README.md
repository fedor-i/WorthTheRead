# Worth Your Read

<!-- mcp-name: io.github.fedor-i/worth-your-read -->

[![CI](https://github.com/fedor-i/WorthTheRead/actions/workflows/ci.yml/badge.svg)](https://github.com/fedor-i/WorthTheRead/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/worth-your-read.svg)](https://pypi.org/project/worth-your-read/)
[![MCP Registry](https://img.shields.io/badge/MCP_Registry-io.github.fedor--i%2Fworth--your--read-5b4bdb.svg)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.fedor-i/worth-your-read)
[![Website](https://img.shields.io/badge/try_it-in_your_browser-0d9488.svg)](https://fedor-i.github.io/WorthTheRead/)

Worth Your Read answers research questions from your own papers and shows where
every sentence comes from. Ask one question across a Zotero collection: each
paper is read on its own, every quote is checked against that paper's text, and
each citation sits right after the part of the sentence it backs. Where papers
disagree, the answer says so. It runs on a local model, so your library never
leaves your machine.

In a side-by-side test (4 questions, 68 papers, the same local model for every
tool, judged by Claude Opus 4.5), it beat PaperQA2 on every accuracy measure:

| | Worth Your Read | PaperQA2 |
| --- | --- | --- |
| Sentences backed by the papers they cite | **95%** | 65 to 69% |
| Sentences with no citation | **0** | 6 to 7 |
| Citations that point at the right paper | **99%** | 89 to 94% |
| Papers drawn on (of 68) | **39** | 16 to 23 |

Method and full results: [benchmark/compare/RESULTS.md](benchmark/compare/RESULTS.md).

It also checks single citations: give it a claim and a DOI and it resolves the
link, checks the paper isn't retracted, reads the **actual results** (not just
the abstract), and rules **SUPPORTED / OVERSTATED / UNSUPPORTED / INSUFFICIENT**,
with quotes checked against the source text.

## Use it in Zotero

Install the local sidecar and the plugin, then right-click a collection and
choose *Ask across this collection*. Steps: [zotero-plugin/README.md](zotero-plugin/README.md#install).
It needs [Ollama](https://ollama.com) with `gemma4:26b`. On a machine with
less memory, `gemma4:e4b` finds about as much in the papers
([results](benchmark/reviews/RESULTS.md)): set the plugin's
`extensions.wyr.model` to it and also run `ollama pull nomic-embed-text`. With
a small gemma the findings are grouped by meaning and ranked rather than merged
by the model, and that needs the embedding model (without it they are merged).

## Use it from an AI assistant (MCP)

The same engine is an MCP server, so an agent can check its own citations
before it shows them to you.

### Quick install

One click: [![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_Worth_Your_Read-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=worth-your-read&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22worth-your-read%22%5D%7D)
[![Add to Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=worth-your-read&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJ3b3J0aC15b3VyLXJlYWQiXX0=)
— or in Claude Code: `claude mcp add worth-your-read -- uvx worth-your-read`.
These need [uv](https://docs.astral.sh/uv/). In clients that support MCP sampling
the judge runs on the client's own model, so **no API key is needed**.

To install it yourself instead:

```bash
pipx install worth-your-read        # or: uv tool install worth-your-read
```

That installs the `worth-your-read` command (the MCP server). Then wire it into
an MCP client — e.g. Claude Desktop's `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "worth-your-read": {
      "command": "worth-your-read",
      "env": { "ANTHROPIC_API_KEY": "sk-ant-...", "WYR_USE_BEDROCK": "0" }
    }
  }
}
```

Restart the client and the tools appear. If `worth-your-read` isn't on
your PATH, use its full path (`pip show -f worth-your-read` locates it) or
`python -m worth_your_read.server`. No API key? If your MCP client supports
**sampling**, the judge runs on the client's own model — omit `ANTHROPIC_API_KEY`
and drop `WYR_USE_BEDROCK`.

## Tools

- **`verify_claim(claim, reference, expected_title="", passes=1)`** — verify one claim
  against a DOI / PMID / PMCID / URL. Returns structured fields plus a
  ready-to-show markdown `card`. `passes=3` judges three times and takes the
  majority; `passes=0` does that only when the first result is borderline.
  A quote that matched the paper only loosely is marked `close_match` and
  shown as "close match: wording differs from the paper".
- **`score_answer(claims, min_confidence=0.0)`** — `claims` is a list of
  `{claim, reference}`. Verifies each, then returns an overall confidence score
  and a ranked **"worth your read"** source list; `min_confidence` screens out
  sources below your bar.
- **`find_sources(query, limit=3, scope="", peer_reviewed_only=False,
  iterative=True)`** — discover real papers for a query across OpenAlex,
  Crossref, Europe PMC (which covers PubMed) and Semantic Scholar in parallel, deduped by DOI and trust-ranked (provider
  agreement, query-match rank, citations, recency, open access, evidence tier).
  Iterative (round 2) follows the **citation trail** of the strongest hits —
  the works they reference plus OpenAlex related works — and folds in papers
  **co-cited by several seeds**, lifting recall on complex questions while the
  order stays deterministic. Retracted papers are dropped. Each source is
  flagged with `cocite` and `via_trail`. A leading `!bang` (`!oa` / `!crossref`
  / `!epmc` / `!pubmed`) scopes it to one provider.
- **`revise_claim(claim, reference, max_rounds=2, broaden=True, want=2)`** —
  the self-improvement loop. Verifies the claim, then each round **revises** it
  (if OVERSTATED/UNSUPPORTED) to match the evidence and **broadens** it by
  discovering up to `want` corroborating papers not already cited — re-verifying
  until the claim is supported by enough independent sources or `max_rounds` is
  hit. Returns the final claim, aggregate verdict + strength, the revision
  trail, and every reference's verdict (discovered ones flagged).
- **`plan_search(question, answers=None)`** — clarify-then-optimize: returns
  clarifying questions, then (with answers) an optimized search plan.
- **`ask_papers(question, references=None, max_papers=6, depth="standard")`** —
  answer a question from several papers (the Zotero *Ask across* engine): every
  finding is quoted and the quote checked word for word, then combined into
  claims (`WYR_COMBINE`, below) with the papers behind and against each, plus a
  short answer.
  No references: `find_sources` picks them. Slow (a model call per paper), so
  it runs on the server's backend (API key, Bedrock or Ollama), not sampling.
- **`deep_search(question, seed_dois=None, max_rounds=8, max_papers=100, summarize=True)`** —
  the Zotero plugin's *Research* search: seeds from all four search providers,
  then snowballs the citation graph (OpenAlex references and citing papers)
  round by round, screening each new paper's title and abstract 0–3 against the
  question, until a round finds nothing new or a cap is hit. Weaker matches are
  followed only one hop from a direct hit. Returns papers grouped as directly
  on the question / supporting evidence / cited core. Slow (minutes); screening
  makes model calls, so set `WYR_SCREEN_MODEL` to run just that step on a
  cheaper or local model: an API or Bedrock model id, or a local one such as
  `ollama:gemma4:e4b` (scoring titles and abstracts is an easy task, so a small
  model is enough). Then, unless `summarize=False`, it answers the question as
  `ask_papers` does from the best papers found (direct hits first, open access
  and most cited preferred; 8 read): each finding quoted and checked, with a
  short answer on top. That adds several minutes. `find_sources` is the quick,
  model-free search.
- **`pdf_links(references)`** — open-access PDF links for up to 25 papers
  (DOI / PMID / PMCID / URL), from OpenAlex, Semantic Scholar and Unpaywall
  (with `WYR_CONTACT_EMAIL`), plus each paper's DOI and PubMed Central page.
  Links only: nothing is downloaded, and a paywalled paper says "no
  open-access PDF found". No model call. To add papers to Zotero with their
  PDFs, paste the DOIs into Zotero's *Add Item by Identifier* (the magic wand).

## How it works

| Stage | Source |
| --- | --- |
| Discover sources | OpenAlex + Crossref + Europe PMC + Semantic Scholar (parallel, keyless) + citation-trail round, deduped by DOI, trust-ranked, retractions dropped |
| Resolve link + retraction check | Crossref (`updated-by` field) + NCBI ID Converter |
| Fetch real results | PMC BioC JSON → Europe PMC XML → preprint HTML (bioRxiv/medRxiv, then arXiv/ar5iv) → OA-publisher HTML → **OA PDF** (OpenAlex/Crossref/Semantic Scholar/Unpaywall, parsed with pypdf) → abstract (Europe PMC, then OpenAlex, then Semantic Scholar). PMCID recovered via Europe PMC when NCBI didn't link it |
| Judge | Claude (forced structured output) |
| Anti-hallucination guard | every quote must be found in the source text (tolerant of PDF extraction noise), else the verdict is forced to INSUFFICIENT |

If no open-access full text is available, the check runs on the abstract only,
is clearly labelled as such, and confidence is capped.

## Setup

```bash
cd worth_your_read
/opt/homebrew/bin/python3.12 -m venv .venv      # needs Python 3.10+
./.venv/bin/pip install -r requirements.txt
cp .env.example .env                            # add your ANTHROPIC_API_KEY
```

## API keys for paper search (optional, free)

Searching works without keys, but OpenAlex and Semantic Scholar limit keyless
use, and a long deep search can run out. Add free keys once and every surface
uses them (MCP server, Zotero sidecar, local web app):

- **Zotero:** *Settings → Worth Your Read → API keys → Save keys*.
- **Anywhere else:** `worth-your-read keys` asks for each key (typing is hidden).

Both save `keys.json` in the data folder (`~/Library/Application Support/WorthYourRead`
on macOS, `~/.worth_your_read` elsewhere), readable only by you, and running
servers pick changes up without a restart. An environment variable
(`WYR_OPENALEX_API_KEY`, `WYR_S2_API_KEY`, `WYR_CONTACT_EMAIL`, `WYR_CORE_API_KEY`,
`WYR_SPRINGER_API_KEY`, `WYR_ELSEVIER_API_KEY`, `WYR_ELSEVIER_INSTTOKEN`)
overrides the file. Deep search uses OpenAlex for the citation graph and
switches to Semantic Scholar when OpenAlex's limit is reached; the result says
which it used.

## Auth backends

The judge runs one of three ways:

1. **Anthropic API key** (default) — set `ANTHROPIC_API_KEY`. `WYR_MODEL`
   picks the model (default `claude-sonnet-5-5`).
2. **AWS Bedrock** — set `WYR_USE_BEDROCK=1` (Claude Code's `CLAUDE_CODE_USE_BEDROCK=1`
   is honored too). Uses the standard AWS credential chain; set `WYR_AWS_PROFILE`
   to choose a profile and `AWS_REGION` (or `AWS_DEFAULT_REGION`; default
   `us-east-1`) for the region. You must also set
   `WYR_BEDROCK_MODEL` to an inference-profile id your account can invoke:

   ```bash
   aws bedrock list-foundation-models --by-provider anthropic   # find your id
   export WYR_USE_BEDROCK=1
   export WYR_BEDROCK_MODEL=us.anthropic.claude-sonnet-4-5-20250929-v1:0
   export AWS_REGION=us-east-1
   ```

   To force the API-key path even under Claude Code, set `WYR_USE_BEDROCK=0`.
   The Bedrock IAM principal needs `bedrock:InvokeModel`, and calls bill your
   AWS account.
3. **Local Ollama** — set `WYR_USE_OLLAMA=1` and `WYR_OLLAMA_MODEL`
   (default `gemma4:e4b`; e.g. `gemma4:26b`) at `WYR_OLLAMA_URL` (default
   `http://localhost:11434`). Nothing leaves the machine except the paper
   lookups themselves. The local judge reads the abstract plus the claim's
   best-matching passages (`WYR_OLLAMA_FOCUS_CHARS`, default 12000; `0` reads
   everything); quotes are still verified against the full text. Asking a
   question reads up to `WYR_OLLAMA_READ_CHARS` (default 18000) of each paper.
   Rewriting claims (`revise_claim`) also runs locally.
   - **Combining findings** across papers: `WYR_COMBINE=merge` lets the model
     merge them; `ranked` groups them by meaning with an Ollama embedding model
     (`WYR_EMBED_MODEL`, default `nomic-embed-text`: `ollama pull
     nomic-embed-text`) and ranks the groups, falling back to the merge without
     it. Default: `ranked` for a small gemma (`e2b`/`e4b`), `merge` otherwise.
   - **Thinking** is off by default, except that a small gemma thinks on
     `_merge,_overview,_unfaithful`. `WYR_OLLAMA_THINK=0` turns it off, `1` on
     for every call, or a comma list of steps (the function that calls the
     model) turns it on only there; each thinking call gets
     `WYR_OLLAMA_THINK_TOKENS` (default 4000) extra tokens.
   - `WYR_OLLAMA_NUM_CTX` (20000), `WYR_OLLAMA_NUM_PREDICT` (1500) and
     `WYR_OLLAMA_TIMEOUT` (600 s) set each call's context, reply length and
     timeout;
     `WYR_CALL_LOG=calls.jsonl` logs each local model call: step, seconds,
     tokens, reply and thinking.

Other optional settings: free API keys `WYR_S2_API_KEY` (Semantic Scholar;
`S2_API_KEY` works too), `WYR_CORE_API_KEY` (CORE repository full text),
`WYR_SPRINGER_API_KEY`, `WYR_ELSEVIER_API_KEY` and `WYR_ELSEVIER_INSTTOKEN`
(publisher OA full text), and `WYR_OPENALEX_API_KEY` and `WYR_CONTACT_EMAIL`
(see the sidecar section); `WYR_HTTP_TIMEOUT` (20 s per request),
`WYR_MAX_TEXT_CHARS` (48000, the most full text kept per paper) and
`WYR_ZOTERO_DIR` (`~/Zotero`, where the sidecar finds attachments).

## Live website (GitHub Pages)

`docs/` is a **static, client-side** web app — no server. Each visitor pastes
their *own* Anthropic API key (kept only in their browser's localStorage); the
whole pipeline (Crossref + Europe PMC retrieval, the judge via a direct call to
the Anthropic API, the quote-verification guard, threshold, worth-your-read)
runs in the browser.

Enable it: GitHub → **Settings → Pages → Build and deployment → Deploy from a
branch → `main` / `docs`**. The site is then served at
`https://fedor-i.github.io/WorthTheRead/`.

Notes: retrieval uses CORS-enabled endpoints (Crossref, Europe PMC); the judge
calls the Anthropic API directly from the browser (`anthropic-dangerous-direct-
browser-access`), so the visitor's key is exposed to the page — standard for a
bring-your-own-key tool, but say so clearly. Link checks and retraction
detection work without a key; only the judge step needs one.

## Local web app (FastAPI, self-host)

`worth_your_read/web/` is a server version that keeps the key on the server
instead of in the browser:

```bash
pip install "worth-your-read[web] @ git+https://github.com/fedor-i/WorthTheRead.git"
export ANTHROPIC_API_KEY=sk-ant-...   WYR_USE_BEDROCK=0
uvicorn worth_your_read.web.app:app --reload   # http://127.0.0.1:8000
```

Besides verifying claims, it can *ask across papers* (`POST /api/ask`), the
same engine as the `ask_papers` tool. That takes minutes, so it isn't on the
static site.

## Local sidecar (for the Zotero plugin)

A small HTTP API on `127.0.0.1:23120` (`WYR_SIDECAR_PORT`) with the same
engine, plus papers already on disk (a Zotero attachment's text cache or any
PDF, readable offline), grounded "ask this paper" answers and summaries, and an
on-disk cache in `WYR_DATA_DIR` (default `~/Library/Application Support/WorthYourRead`).

```bash
pip install "worth-your-read[sidecar] @ git+https://github.com/fedor-i/WorthTheRead.git"
WYR_USE_OLLAMA=1 WYR_OLLAMA_MODEL=gemma4:26b wyr-sidecar
```

The Zotero plugin starts `wyr-sidecar` itself when it first needs it (with
Ollama and `gemma4:26b`) and stops it when Zotero quits, so running it by hand
is only needed for other clients or custom environment variables.

Every call needs the header `X-WYR-Token` (the token is created on first run in
`$WYR_DATA_DIR/sidecar.token`, readable only by you). Model work runs as jobs,
one at a time: `POST /jobs {"kind": ..., "args": ...}` returns a `job_id`; poll
`GET /jobs/{job_id}`. Kinds: `verify`, `ask`, `ask_many` (one question across several papers; optional `max_papers`, default all), `summarize`, `revise`, `suggest`,
`find`, `plan`, `locate` (on-page rectangles of quotes, for highlights),
`research` (snowball the citation graph from a question until it runs dry; reports `progress`).
Research uses OpenAlex heavily; without a key OpenAlex allows a small daily
request budget, so set `WYR_OPENALEX_API_KEY` (and `WYR_CONTACT_EMAIL`) for regular use.
OpenAlex responses are cached on disk, so repeat searches cost nothing; a
fresh search typically needs ~50–110 requests (citing papers are looked up 25
at a time). To stay on topic, the local model scores each candidate 0–3 against
the question's *outcome*, and a weaker match (2) is only followed one citation
hop from a direct hit; further out it must be cited by two accepted papers. The
summary says when either limit shaped the result. Optional: `WYR_SEMANTIC_STAGE1=1`
(with the `semantic` extra, scikit-learn) pre-ranks candidates by TF-IDF + LSA
closeness to the question and the papers that answer it directly, instead of
word overlap — on the metformin benchmark it found more direct hits (40 vs 29)
at the same recall and model cost, so it's off by default. Duplicate records of one
paper and correction notices are collapsed. A paper is `{"attachment_key": "ABCD1234"}`, `{"pdf_path": ...}`
or `{"reference": "<DOI>"}`; verified quotes carry the `page` they're on.

## Tests

```bash
# from the project root (one level up); offline, no model needed
./worth_your_read/.venv/bin/python -m pytest worth_your_read/tests
```

## Smoke test

```bash
# from the project root (one level up)
./worth_your_read/.venv/bin/python -m worth_your_read.smoke_test
```

Retrieval + retraction detection run without a key; the judge path runs when
`ANTHROPIC_API_KEY` is set.

## Run as an MCP server (stdio)

```bash
./worth_your_read/.venv/bin/python -m worth_your_read.server
```

Wire it into an MCP client (e.g. Claude Desktop `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "worth-your-read": {
      "command": "/absolute/path/to/worth_your_read/.venv/bin/python",
      "args": ["-m", "worth_your_read.server"],
      "cwd": "/absolute/path/to/ScienceJudge",
      "env": { "ANTHROPIC_API_KEY": "sk-ant-..." }
    }
  }
}
```

## Status

Offline tests cover the pipeline without a model. Benchmarks with their results:
the comparison with PaperQA2 ([benchmark/compare](benchmark/compare/RESULTS.md)),
multi-source attribution ([benchmark/multi_source_results.md](benchmark/multi_source_results.md))
and recovering a review's key statements from the papers it cites
([benchmark/reviews](benchmark/reviews/RESULTS.md)).

## Limitations

- Open-access full text, or PDFs already in your library; paywalled papers
  outside your library fall back to the abstract.
- The judge is evidence-locating, not peer review; it flags when a claim needs
  domain expertise it lacks.
