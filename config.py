"""Central configuration, read from the environment with sane defaults."""
import os
import re

# Model used by the judge. Overridable so you can flip to a stronger model for
# hard cases without touching code.
MODEL = os.environ.get("WYR_MODEL", "claude-sonnet-5-5")

# --- Auth backend -----------------------------------------------------------
# Two ways to reach Claude:
#   1) a plain ANTHROPIC_API_KEY (default), or
#   2) AWS Bedrock, when WYR_USE_BEDROCK is truthy (we also honor Claude Code's
#      CLAUDE_CODE_USE_BEDROCK). Bedrock uses the standard AWS credential chain
#      (env vars, ~/.aws, instance role); set WYR_AWS_PROFILE to pick a profile.
def _truthy(v: str) -> bool:
    return str(v).strip().lower() not in ("", "0", "false", "no")

USE_BEDROCK = _truthy(os.environ.get("WYR_USE_BEDROCK",
                                     os.environ.get("CLAUDE_CODE_USE_BEDROCK", "")))
AWS_REGION = (os.environ.get("AWS_REGION")
              or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1")
AWS_PROFILE = os.environ.get("WYR_AWS_PROFILE", "").strip()

# Bedrock uses inference-profile model ids, which differ from the public API id
# above (e.g. "us.anthropic.claude-sonnet-4-5-20250929-v1:0"). This MUST be set
# to one your account can invoke; find yours with:
#   aws bedrock list-foundation-models --by-provider anthropic
BEDROCK_MODEL = os.environ.get("WYR_BEDROCK_MODEL", "").strip()

# Model for deep search's relevance screening (titles + abstracts scored 0-3),
# an easy task worth a cheaper model: an API model id, a Bedrock
# inference-profile id when on Bedrock, or "ollama:<name>" for a local model
# (e.g. ollama:gemma4:e4b) while the judge stays on Claude. Empty = the judge's model.
SCREEN_MODEL = os.environ.get("WYR_SCREEN_MODEL", "").strip()

# --- Local judge via Ollama (optional) -------------------------------------
# When WYR_USE_OLLAMA is truthy, the judge runs on a LOCAL Ollama model instead
# of Claude. The Python quote-verification guard (judge.finalize) is identical
# whichever backend produced the raw judgement, so a small local model stays
# safe against fabricated support.
USE_OLLAMA = _truthy(os.environ.get("WYR_USE_OLLAMA", ""))
OLLAMA_URL = os.environ.get("WYR_OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("WYR_OLLAMA_MODEL", "gemma4:e4b")
OLLAMA_NUM_CTX = int(os.environ.get("WYR_OLLAMA_NUM_CTX", "20000"))
OLLAMA_NUM_PREDICT = int(os.environ.get("WYR_OLLAMA_NUM_PREDICT", "1500"))
OLLAMA_TIMEOUT = float(os.environ.get("WYR_OLLAMA_TIMEOUT", "600"))
# A small gemma (e2b/e4b). Its defaults below differ from a larger model's.
SMALL_MODEL = bool(re.search(r":e\d+b", OLLAMA_MODEL))

# How ask_many combines findings (WYR_COMBINE): "merge" lets the model choose
# what stays; "ranked" groups them by embedding (EMBED_MODEL, pulled into
# Ollama: `ollama pull nomic-embed-text`) and ranks the groups, so a small
# model only writes. Without the embedding model, "ranked" falls back to the
# merge. Unset: ranked for a small gemma on Ollama, whose merge drops findings
# to keep to 10 claims (benchmark/reviews/RESULTS.md); merge otherwise.
EMBED_MODEL = os.environ.get("WYR_EMBED_MODEL", "nomic-embed-text")
COMBINE = os.environ.get("WYR_COMBINE", "ranked" if USE_OLLAMA and SMALL_MODEL else "merge")

# Let a gemma "thinking" model reason before it answers (WYR_OLLAMA_THINK):
# "1" thinks on every call; a comma list of steps (the function that calls the
# model, e.g. "_merge,_vote") thinks only there; "0" never. Unset, a small
# gemma thinks on the three steps it needs: without it, its merge is vague,
# its short answer can come back empty and its wording check flags nitpicks
# (benchmark/reviews/RESULTS.md). Larger models don't think. Reasoning tokens
# come out of num_predict, so a thinking call gets OLLAMA_THINK_TOKENS more.
SMALL_MODEL_THINK = "_merge,_overview,_unfaithful"
_think = os.environ.get("WYR_OLLAMA_THINK", SMALL_MODEL_THINK if SMALL_MODEL else "").strip()
OLLAMA_THINK = _think.lower() in ("1", "true", "yes", "on")
OLLAMA_THINK_STEPS = set() if OLLAMA_THINK or _think.lower() in ("", "0", "false", "no", "off") else {x.strip() for x in _think.split(",") if x.strip()}
# Planning a search is one short call that decides everything after it: a small
# model unpacks the question far better when it thinks first.
ALWAYS_THINK_STEPS = {"search_queries"}
OLLAMA_THINK_TOKENS = int(os.environ.get("WYR_OLLAMA_THINK_TOKENS", "4000"))
# A file to append one JSON line per local model call: the step that made it,
# seconds, and Ollama's token counts (plus the thinking text, when on). Off when empty.
CALL_LOG = os.environ.get("WYR_CALL_LOG", "")
# Characters of paper text the LOCAL judge reads: the abstract plus the claim's
# best BM25-matched passages (see focus.py). Smaller is faster; 0 = read it all.
# Quotes are still verified against the full text either way.
OLLAMA_FOCUS_CHARS = int(os.environ.get("WYR_OLLAMA_FOCUS_CHARS", "12000"))
# The most of a paper read to answer a question (answer.ask; see answer.DEPTHS
# for how much below this each depth reads). A question spans more of a paper
# than one claim does: at 12000 the best passage for 7 of 11 missed review
# statements was left out.
OLLAMA_READ_CHARS = int(os.environ.get("WYR_OLLAMA_READ_CHARS", "18000"))

# Contact email for the Crossref / NCBI "polite pools". Optional — we only send
# it when the user explicitly sets it, never a personal address by default.
# CONTACT_EMAIL: see KEYS below (environment variable, else keys.json).

# OpenAlex API key (optional, free at openalex.org). Without one OpenAlex allows
# a small daily request budget; research mode's citation snowball uses many.
# OPENALEX_API_KEY: see KEYS below (environment variable, else keys.json).
# Research stage-1 filter by semantic closeness (TF-IDF + LSA, needs scikit-learn)
# instead of word overlap. Off by default: on the metformin benchmark it found
# more direct hits (40 vs 29) but didn't cut drift or model calls.
SEMANTIC_STAGE1 = os.environ.get("WYR_SEMANTIC_STAGE1", "") == "1"

# Semantic Scholar API key (optional). Keyless works but is heavily rate-limited;
# a key makes the S2 discovery provider and PDF/abstract fallback reliable.
# S2_API_KEY: see KEYS below (environment variable, else keys.json).

# CORE (core.ac.uk) API key (optional, free for academics at core.ac.uk/services/api).
# CORE aggregates green-OA institutional-repository copies and serves their
# extracted fullText via an authenticated JSON API. Its anonymous download links
# are bot-blocked, so the CORE full-text tier is INACTIVE without this key.
# CORE_API_KEY: see KEYS below (environment variable, else keys.json).

# Publisher open-access full-text APIs (optional, free keys). These are the
# sanctioned machine path to each publisher's OA content — not bot-blocked like
# the public web pages. Each tier is INACTIVE without its key.
#   Springer Nature OA API  -> JATS full text for Springer/Nature/BMC OA
#                              (free key: dev.springernature.com)
#   Elsevier Article API    -> full text for Elsevier OA articles; subscription
#                              content too IF an institutional token is set
#                              (free key: dev.elsevier.com)
# SPRINGER_API_KEY: see KEYS below (environment variable, else keys.json).
# ELSEVIER_API_KEY: see KEYS below (environment variable, else keys.json).
# ELSEVIER_INSTTOKEN: see KEYS below (environment variable, else keys.json).

# User-Agent all outbound requests carry (good web citizenship + polite pool);
# built from CONTACT_EMAIL in __getattr__ below.
_ua = "WorthYourRead/0.1 (https://github.com/; mailto:{})"

# Where the sidecar keeps its on-disk cache and auth token.
DATA_DIR = os.path.expanduser(os.environ.get(
    "WYR_DATA_DIR", "~/Library/Application Support/WorthYourRead"
    if os.uname().sysname == "Darwin" else "~/.worth_your_read"))

# Network timeout (seconds) for every outbound HTTP call.
HTTP_TIMEOUT = float(os.environ.get("WYR_HTTP_TIMEOUT", "20"))

# Hard cap on how much full text we hand the judge (characters). We truncate
# rather than chunk/embed — fine for an MVP.
MAX_TEXT_CHARS = int(os.environ.get("WYR_MAX_TEXT_CHARS", "48000"))

# --- API keys: environment variable, else the shared keys file ----------------
# One file every surface reads (MCP server, Zotero sidecar, web app), written by
# Zotero's Worth Your Read settings pane or `worth-your-read keys`. Re-read when
# it changes, so a key added while a server runs takes effect without a restart.
KEYS = {   # attribute: (environment variables, label)
    "OPENALEX_API_KEY": (("WYR_OPENALEX_API_KEY",), "OpenAlex API key (openalex.org)"),
    "S2_API_KEY": (("WYR_S2_API_KEY", "S2_API_KEY"), "Semantic Scholar API key (semanticscholar.org/product/api)"),
    "CONTACT_EMAIL": (("WYR_CONTACT_EMAIL",), "Contact email (Crossref/Unpaywall polite pools; enables Unpaywall)"),
    "CORE_API_KEY": (("WYR_CORE_API_KEY",), "CORE API key (core.ac.uk)"),
    "SPRINGER_API_KEY": (("WYR_SPRINGER_API_KEY",), "Springer Nature API key (dev.springernature.com)"),
    "ELSEVIER_API_KEY": (("WYR_ELSEVIER_API_KEY",), "Elsevier API key (dev.elsevier.com)"),
    "ELSEVIER_INSTTOKEN": (("WYR_ELSEVIER_INSTTOKEN",), "Elsevier institutional token"),
}
_keys_cache = {"mtime": None, "data": {}}


def keys_path() -> str:
    return os.path.join(DATA_DIR, "keys.json")


def saved_keys() -> dict:
    """The keys file's contents ({} when missing or unreadable), cached by mtime."""
    import json
    try:
        m = os.path.getmtime(keys_path())
    except OSError:
        return {}
    if m != _keys_cache["mtime"]:
        try:
            with open(keys_path()) as fh:
                data = json.load(fh)
            _keys_cache.update(mtime=m, data={k: str(v).strip() for k, v in data.items()
                                              if k in KEYS and str(v).strip()})
        except Exception:
            _keys_cache.update(mtime=m, data={})
    return _keys_cache["data"]


def save_keys(values: dict) -> str:
    """Merge `values` into the keys file (an empty value removes that key), owner-only."""
    import json
    data = {**saved_keys(), **{k: str(v).strip() for k, v in values.items() if k in KEYS}}
    data = {k: v for k, v in data.items() if v}
    os.makedirs(DATA_DIR, exist_ok=True)
    fd = os.open(keys_path(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh, indent=1)
    os.chmod(keys_path(), 0o600)
    return keys_path()


def __getattr__(name):
    if name in KEYS:
        for env in KEYS[name][0]:
            if os.environ.get(env, "").strip():
                return os.environ[env].strip()
        return saved_keys().get(name, "")
    if name == "USER_AGENT":
        email = __getattr__("CONTACT_EMAIL")
        return _ua.format(email) if email else "WorthYourRead/0.1"
    raise AttributeError(name)
