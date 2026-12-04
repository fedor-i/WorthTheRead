"""Offline tests for the guard, focus, local-library and sidecar plumbing.
No model and no network: run with `python -m pytest worth_your_read/tests`."""
import json
import re

import pytest

from worth_your_read import answer, fetch, focus, judge, library, store

QUOTE = ("for most study designs and settings, it is more likely for a research "
         "claim to be false than true")
PAGES = ["Essay\nWhy Most Published Research Findings Are False\nSummary " + QUOTE + ".",
         "Results\nThe probability that a finding is true depends on power and bias.",
         "Corollary 1: The smaller the studies conducted, the less likely the "
         "research findings are to be true."]


def _fetched():
    out = {"sections": {"abstract": PAGES[0], "results": PAGES[1] + " " + PAGES[2]},
           "source": "zotero_fulltext", "open_access": False}
    return fetch.assemble(out)


def _supported(quote=QUOTE):
    return {"verdict": "SUPPORTED", "confidence": 1.0,
            "aspects": [{"type": "outcome", "text": "findings false",
                         "status": "ENTAILED", "quote": quote}],
            "evidence": [{"quote": quote, "stance": "ENTAILS"}]}


# --- scope backstop -------------------------------------------------------------

def test_universal_claim_backed_by_most_is_overstated():
    r = judge.finalize(_supported(), _fetched(),
                       "Most findings are false, regardless of study design or field.")
    assert r["verdict"] == "OVERSTATED"
    assert r["confidence"] <= 0.6
    assert any(a["type"] == "scope" and a["status"] == "ABSENT" for a in r["aspects"])


def test_faithful_scope_stays_supported():
    r = judge.finalize(_supported(), _fetched(),
                       "For most study designs, a claim is more likely false than true.")
    assert r["verdict"] == "SUPPORTED"


def test_scope_backstop_ignores_all_cause():
    assert judge._UNIVERSAL_CLAIM_RE.search("Statins reduce all-cause mortality") is None


def test_invented_scope_on_plain_claim_is_ignored():
    data = _supported()
    data["aspects"].append({"type": "scope", "text": "essential", "status": "ABSENT", "quote": ""})
    r = judge.finalize(data, _fetched(), "For most study designs, claims are likely false.")
    assert r["verdict"] == "SUPPORTED"


def test_model_scope_contradiction_is_kept():
    data = _supported()
    data["aspects"].append({"type": "scope", "text": "regardless of design",
                            "status": "CONTRADICTED", "quote": QUOTE})
    r = judge.finalize(data, _fetched(), "Findings are false regardless of design.")
    assert r["verdict"] == "OVERSTATED"


def test_fabricated_quote_still_insufficient():
    r = judge.finalize(_supported("a sentence that is nowhere in this paper at all"),
                       _fetched(), "Most findings are false.")
    assert r["verdict"] == "INSUFFICIENT"


# --- revise unwrapping --------------------------------------------------------------

@pytest.mark.parametrize("raw", ['{"rewritten_claim": "X holds for most designs."}',
                                 '```\nX holds for most designs.\n```',
                                 '"X holds for most designs."'])
def test_clean_revision(raw):
    assert judge._clean_revision(raw) == "X holds for most designs."


# --- focus ---------------------------------------------------------------------------

def test_focus_keeps_relevant_passage_and_fits_budget():
    filler = " ".join(f"Unrelated sentence number {i} about methods." for i in range(400))
    text = (f"## ABSTRACT\nShort abstract.\n## RESULTS\n{filler} "
            f"Corollary 1: The smaller the studies, the less likely findings are true. {filler}")
    out = focus.focus_text("smaller studies less likely true", text, 3000)
    assert len(out) <= 3200
    assert "Corollary 1" in out and "Short abstract." in out


def test_focus_leaves_out_reference_lists_but_not_cited_results():
    ref = ("Wilson A, Kirilovsky D (2006) A soluble carotenoid protein involved in phycobilisome-related "
           "energy dissipation. Plant Cell 18:992–1007 [ DOI ] [ PubMed ] [ Google Scholar ]")
    result = ("The OCP from wild-type cells held 60% echinenone and 30% hECN carotenoid "
              "(Punginelli et al., 2009), and the carotenoid protein quenched fluorescence.")
    assert focus.is_reference(ref) and not focus.is_reference(result)
    filler = " ".join(f"Unrelated sentence number {i} about methods." for i in range(400))
    out = focus.focus_text("carotenoid protein", f"## ABSTRACT\nShort.\n## RESULTS\n{filler} {result} {filler} "
                           f"{ref} {filler}", 3000)
    assert "Punginelli" in out and "Plant Cell" not in out
    intro = f"## ABSTRACT\nShort.\n## INTRODUCTION\n{result}\n## RESULTS\n{filler}"
    assert "Punginelli" in focus.focus_text("carotenoid protein", intro, 3000)
    assert "Punginelli" not in focus.focus_text("carotenoid protein", intro, 3000, skip=("introduction",))


def test_reading_window_grows_with_the_paper_up_to_the_cap(monkeypatch):
    monkeypatch.setattr(answer.config, "OLLAMA_READ_CHARS", 18000)
    body = lambda n: "## ABSTRACT\nShort.\n## INTRODUCTION\n" + "Background. " * 3000 + "\n## RESULTS\n" + \
        " ".join(f"Result {i} was measured." for i in range(n))
    own = lambda n: focus.own_length(body(n), ("introduction", "methods"))
    assert own(100) < 3000                                       # the introduction doesn't count
    assert answer._read_chars(body(100), "standard") == 6000      # at least 6000
    assert answer._read_chars(body(1000), "standard") == own(1000) // 2
    assert answer._read_chars(body(5000), "standard") == 18000    # at most the cap
    assert answer._read_chars(body(1000), "deep") == 18000
    # a short paper's introduction is left out too
    assert "Background" not in focus.focus_text("result", body(10), 6000, skip=("introduction",))


def test_focus_returns_short_text_unchanged():
    assert focus.focus_text("q", "## ABSTRACT\nshort", 12000) == "## ABSTRACT\nshort"


# --- local library ------------------------------------------------------------------

def test_library_reads_zotero_cache_and_locates_pages(tmp_path, monkeypatch):
    key = "ABCD1234"
    d = tmp_path / "storage" / key
    d.mkdir(parents=True)
    (d / library.FT_CACHE).write_text("\f".join(PAGES), encoding="utf-8")
    monkeypatch.setenv("WYR_ZOTERO_DIR", str(tmp_path))
    f = library.load(attachment_key=key)
    assert f["source"] == "zotero_fulltext" and len(f["pages"]) == 3
    assert library.page_of(QUOTE, f["pages"]) == 1
    assert library.page_of("the less likely the research findings are to be true", f["pages"]) == 3
    assert library.page_of("never written anywhere in these pages", f["pages"]) is None


# --- grounded answers ------------------------------------------------------------------

def test_answer_marks_ungrounded_claims(monkeypatch):
    raw = json.dumps({"claims": [
        {"claim": "Most claims are likely false for most designs.", "quotes": [QUOTE]},
        {"claim": "The author recommends banning p-values.", "quotes": ["p-values must be banned outright"]},
    ], "not_addressed": ["funding"]})
    monkeypatch.setattr(answer, "_complete", lambda s, u: raw)
    r = answer.ask("What does it argue?", _fetched())
    assert [c["status"] for c in r["claims"]] == ["GROUNDED", "UNGROUNDED"]
    assert r["grounded"] == 1 and r["ungrounded"] == 1
    assert 0 < r["confidence"] <= 0.7
    html = answer.note_html(r, "Ioannidis 2005")
    assert "Not verified against the text" in html and "banning" in html


def _paper(label, text, full=True):
    return {"label": label, "fetched": {"full_text": text, "has_fulltext": full}}


_A_TEXT = "Metformin lowered all-cause mortality by 12% in the treated arm. Adverse events were mild."
_B_TEXT = "Among older adults, metformin users lived longer than matched controls."


def _fake_model(merge_reply):
    """Per-paper answers keyed on the paper text; the merge returns `merge_reply`."""
    def complete(system, user, max_tokens=1500):
        if system == answer._MERGE_SYSTEM:
            return merge_reply
        if "lowered all-cause mortality" in user:
            return json.dumps({"claims": [
                {"claim": "Mortality fell by 12%.", "quotes": ["Metformin lowered all-cause mortality by 12%"]},
                {"claim": "It doubled lifespan.", "quotes": ["metformin doubled lifespan"]}]})
        return json.dumps({"claims": [
            {"claim": "Users lived longer.", "quotes": ["metformin users lived longer than matched controls"]}]})
    return complete


def test_ask_many_asks_each_paper_then_merges_by_claim_id(monkeypatch):
    merge = json.dumps({"claims": [
        {"claim": "Metformin was linked to lower mortality and longer life [P1, P2].", "from": ["C1", "C2"]},
        {"claim": "It cures ageing.", "from": ["C9"]}],             # points at nothing
        "not_addressed": ["cost"]})
    monkeypatch.setattr(answer, "_complete", _fake_model(merge))
    seen = []
    r = answer.ask_many("Does metformin extend life?",
                        [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT), _paper("Empty", "")],
                        progress=seen.append)
    first = r["claims"][0]
    assert first["status"] == "GROUNDED" and {s["paper"] for s in first["sources"]} == {1, 2}
    assert first["claim"] == "Metformin was linked to lower mortality and longer life."
    assert r["claims"][1]["status"] == "UNGROUNDED"
    # the fabricated per-paper quote ("doubled lifespan") never reaches the answer
    assert "doubled" not in json.dumps(r["claims"])
    assert r["merged"] and r["skipped"] == ["Empty"] and all(p["used"] for p in r["papers"])
    assert [p["stage"] for p in seen] == ["draft", "paper", "paper", "merge", "check", "vote", "wording"] and r["not_addressed"] == ["cost"]
    assert 0 < r["confidence"] <= 0.7


def test_ask_many_keeps_findings_the_merge_drops_or_garbles(monkeypatch):
    # The merge uses only C1 and is cut off mid-way: C2 must still be in the answer.
    cut = '{"claims": [{"claim": "Mortality fell.", "from": ["C1"]}, {"claim": "Users li'
    monkeypatch.setattr(answer, "_complete", _fake_model(cut))
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)])
    assert r["truncated"] and [c["claim"] for c in r["claims"]] == ["Mortality fell.", "Users lived longer."]
    assert [c["extra"] for c in r["claims"]] == [False, True]     # the dropped one is marked as extra
    # Unreadable merge output: the per-paper findings are the answer.
    monkeypatch.setattr(answer, "_complete", _fake_model("not json at all"))
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)])
    assert not r["merged"] and len(r["claims"]) == 2 and r["grounded"] == 2


def test_ask_many_caps_papers_and_reports_the_rest(monkeypatch):
    monkeypatch.setattr(answer, "_complete", lambda s, u, max_tokens=1500: "{}")
    papers = [_paper(f"P{i}", "metformin lifespan " * (i + 1)) for i in range(answer.MAX_PAPERS + 3)]
    r = answer.ask_many("metformin lifespan", papers, max_papers=answer.MAX_PAPERS)
    assert len(r["papers"]) == answer.MAX_PAPERS and len(r["skipped"]) == 3
    assert [x["reason"] for x in r["left_out"]] == ["limit"] * 3
    # The limit is the caller's to set; unreadable papers are reported apart.
    r = answer.ask_many("metformin lifespan", papers + [_paper("Empty", "")], max_papers=4)
    assert len(r["papers"]) == 4
    assert sorted(x["reason"] for x in r["left_out"]) == ["limit"] * (len(papers) - 4) + ["no_text"]


def test_ask_many_merges_many_findings_in_parts(monkeypatch):
    # 30 papers x 1 finding, batches of 8: no merge call ever sees more than 8
    # claims, every paper is still read, and the final claim rests on papers
    # from different parts.
    monkeypatch.setattr(answer, "MERGE_BATCH", 8)
    sizes = []
    def complete(system, user, max_tokens=1500):
        if system != answer._MERGE_SYSTEM:
            return json.dumps({"claims": [{"claim": "Users lived longer.",
                                           "quotes": ["metformin users lived longer than matched controls"]}]})
        n = len(re.findall(r"\nC\d+ ", user))
        sizes.append(n)
        # merge the first two claims of whatever it is given
        return json.dumps({"claims": [{"claim": "Merged.", "from": ["C1", "C2"]}]})
    monkeypatch.setattr(answer, "_complete", complete)
    papers = [_paper(f"P{i}", _B_TEXT) for i in range(30)]
    r = answer.ask_many("Did users live longer?", papers)
    assert len(r["papers"]) == 30 and not r["skipped"] and max(sizes) <= 8
    main = [c for c in r["claims"] if not c["extra"]]
    assert len(main) == 1 and len({s["paper"] for s in main[0]["sources"]}) == 4
    # nothing is lost: every paper's finding is in the answer, merged or as a further finding
    assert {s["paper"] for c in r["claims"] for s in c["sources"]} == set(range(1, 31))


def test_ask_many_prunes_findings_that_do_not_back_the_merged_claim(monkeypatch):
    # The merge lumps both findings under one sentence; the check keeps only C1.
    merge = json.dumps({"claims": [{"claim": "Mortality fell by 12%.", "from": ["C1", "C2"]},
                                   {"claim": "Something neither says.", "from": ["C1", "C2"]}]})
    base = _fake_model(merge)
    asked = []
    def complete(system, user, max_tokens=1500):
        if system == answer._PART_SYSTEM:
            asked.append(user)
            return json.dumps({"all": ["C1"] if "12%" in user.split("FINDINGS")[0] else []})
        return base(system, user, max_tokens)
    monkeypatch.setattr(answer, "_complete", complete)
    seen = []
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)],
                        progress=seen.append)
    first, second = r["claims"][0], r["claims"][1]
    assert {s["paper"] for s in first["sources"]} == {1}
    assert second["status"] == "UNGROUNDED" and not second["sources"]
    # Cohort B's finding, pruned from both, is still in the answer as a further finding
    assert [c["claim"] for c in r["claims"] if c["extra"]] == ["Users lived longer."]
    assert len(asked) == 2 and [p["stage"] for p in seen].count("check") == 2
    # A check that doesn't answer leaves the merge's ids as they were.
    monkeypatch.setattr(answer, "_complete", lambda s, u, max_tokens=1500:
                        "garbled" if s == answer._PART_SYSTEM else base(s, u, max_tokens))
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)])
    assert {s["paper"] for s in r["claims"][0]["sources"]} == {1, 2}


def test_the_whole_sentence_check_keeps_only_what_backs_it(monkeypatch):
    # Not on the answer's path (it uses the part check), but the benchmark compares the two.
    found = [(1, "Mortality fell by 12%.", ["q"]), (2, "Users lived longer.", ["q"])]
    monkeypatch.setattr(answer, "_complete", lambda s, u, max_tokens=1500: json.dumps({"support": ["C1"]}))
    assert answer._supporting("Mortality fell by 12%.", found, {0, 1}) == {0}
    monkeypatch.setattr(answer, "_complete", lambda s, u, max_tokens=1500: "garbled")
    assert answer._supporting("Mortality fell by 12%.", found, {0, 1}) == {0, 1}


def test_ask_many_parts_keeps_a_finding_that_backs_half_the_sentence(monkeypatch):
    merge = json.dumps({"claims": [{"claim": "Mortality fell by 12% and users lived longer.", "from": ["C1", "C2"]}]})
    base = _fake_model(merge)
    def complete(system, user, max_tokens=1500):
        if system == answer._PART_SYSTEM:
            return json.dumps({"findings": [{"id": "C1", "backs": "part", "part": "Mortality fell by 12%"},
                                            {"id": "C2", "backs": "part", "part": "words not in the sentence"}]})
        return base(system, user, max_tokens)
    monkeypatch.setattr(answer, "_complete", complete)
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)])
    first = r["claims"][0]
    assert first["status"] == "GROUNDED" and {s["paper"] for s in first["sources"]} == {1, 2}
    # a part the model made up isn't placed; the source is still cited (at the end)
    assert {s["paper"]: s["part"] for s in first["sources"]} == {1: "Mortality fell by 12%", 2: None}


def test_an_over_long_merge_is_merged_once_more(monkeypatch):
    monkeypatch.setattr(answer, "MAX_ANSWER_CLAIMS", 1)
    merges = []
    def complete(system, user, max_tokens=1500):
        if system == answer._MERGE_SYSTEM:
            merges.append(user)
            if len(merges) == 1:      # ignores the limit: one sentence per finding
                return json.dumps({"claims": [{"claim": "Mortality fell.", "from": ["C1"]},
                                              {"claim": "Users lived longer.", "from": ["C2"]}]})
            return json.dumps({"claims": [{"claim": "Metformin users lived longer.", "from": ["C1", "C2"]}]})
        return _fake_model("{}")(system, user, max_tokens)
    monkeypatch.setattr(answer, "_complete", complete)
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)])
    main = [c for c in r["claims"] if not c["extra"]]
    assert len(merges) == 2 and [c["claim"] for c in main] == ["Metformin users lived longer."]
    assert {s["paper"] for s in main[0]["sources"]} == {1, 2}


def _found_items(papers):
    found = [(n, f"finding {i}", ["q"]) for i, n in enumerate(papers)]
    return found, [(t, {i}) for i, (_, t, _) in enumerate(found)]


def test_a_merge_reference_to_a_paper_is_not_read_as_an_item_number():
    found, items = _found_items([1, 2, 3, 23, 23])
    assert answer._refs(["C2"], items, found) == {1}
    assert answer._refs(["P23"], items, found) == {3, 4}     # not out of range, so not lost
    assert answer._refs(["P3"], items, found) == {2}         # paper 3, which is the third item only by chance
    assert answer._refs(["P1", "C5"], items, found) == {0, 4}
    assert answer._refs(["C9"], items, found) == set() and answer._refs(None, items, found) == set()


def test_a_bad_merge_reply_does_not_lose_the_findings_it_skipped():
    found, items = _found_items([1, 2, 3])
    assert answer._survivors([("All.", {0})], {}, items) == [("All.", {0})]      # a clean reply may drop some
    cut_off = answer._survivors([("All.", {0})], {"truncated": True}, items)
    assert cut_off == [("All.", {0}), items[1], items[2]]
    no_refs = answer._survivors([("All.", {0}), ("Nothing cited.", set())], {}, items)
    assert no_refs == [("All.", {0}), items[1], items[2]]
    assert answer._survivors([], {}, items) == items


def test_later_papers_reach_the_answer_when_a_merge_names_papers(monkeypatch):
    monkeypatch.setattr(answer, "MERGE_BATCH", 2)
    found = [(n, f"finding of paper {n}", ["q"]) for n in range(1, 9)]
    chosen = [{"label": f"Paper {n}"} for n in range(1, 9)]
    def complete(system, user, max_tokens=1500):
        papers = re.findall(r"\[(P\d+)\] Paper", user)
        return json.dumps({"claims": [{"claim": f"About {p}.", "from": [p]} for p in papers]})
    monkeypatch.setattr(answer, "_complete", complete)
    monkeypatch.setattr(answer, "_supporting_parts", lambda text, found, ids: (ids, {}))
    final, _, _ = answer._combine_merge("Q?", chosen, found, lambda **k: None)
    assert {found[i][0] for _, ids, _ in final for i in ids} == set(range(1, 9))


def test_a_cut_off_second_merge_does_not_replace_the_answer(monkeypatch):
    monkeypatch.setattr(answer, "MAX_ANSWER_CLAIMS", 1)
    found = [(n, f"finding of paper {n}", ["q"]) for n in (1, 2, 3)]
    replies = [json.dumps({"claims": [{"claim": f"Sentence {k}.", "from": [f"C{k}"]} for k in (1, 2, 3)]}),
               '{"claims": [{"claim": "Only this.", "from": ["C1"]}, {"claim": "Cut o']
    monkeypatch.setattr(answer, "_complete", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(answer, "_supporting_parts", lambda text, found, ids: (ids, {}))
    final, _, _ = answer._combine_merge("Q?", [{"label": "P"}] * 3, found, lambda **k: None)
    assert [t for t, _, _ in final] == ["Sentence 1.", "Sentence 2.", "Sentence 3."]


def test_merged_sentence_numbers_must_come_from_its_findings(monkeypatch):
    assert answer._unsourced_numbers("a 2ly% to 61% excess risk",
                                     ["a significant 24% to 61% excess risk (P<0.001)"]) == ["2"]
    assert answer._unsourced_numbers("rose from 10,000 to 48.5 mg (\u22121.2)",
                                     ["10000 then 48.5", "-1.2"]) == []
    assert answer._strip_ids("Mortality fell [C6], and rose [C1, C17] [P2].") == "Mortality fell, and rose."
    assert answer._strip_ids("Risk fell (C1, C2, C3) and rose (C5).") == "Risk fell and rose."
    assert answer._strip_ids("Group (P<0.05) in type (C1) cells.") == "Group (P<0.05) in type cells."
    assert answer._unsourced_numbers("In type 2 diabetes, CO2 fell by 30%", ["CO2 fell by 30%"]) == []
    merge = json.dumps({"claims": [{"claim": "Mortality fell by 21% [C1].", "from": ["C1"]}]})
    monkeypatch.setattr(answer, "_complete", _fake_model(merge))
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)])
    first = r["claims"][0]
    assert first["claim"] == "Mortality fell by 21%." and first["unsourced_numbers"] == ["21"]


def test_overview_answers_from_the_merged_claims_and_is_checked_like_them(monkeypatch):
    def complete(system, user, max_tokens=1500):
        if system == answer._MERGE_SYSTEM:
            return json.dumps({"claims": [{"claim": "Mortality fell in the trial.", "from": ["C1"]},
                                          {"claim": "The cohort saw no change.", "from": ["C2"]}]})
        if system == answer._OVERVIEW_SYSTEM:
            assert "C1 [P1] (1 paper) Mortality fell in the trial." in user and "C2 [P2] (1 paper) The cohort saw no change." in user
            assert "MAX SENTENCES: 5" in user
            return json.dumps({"sentences": [
                {"text": "Not settled: mortality fell by 21% in one paper [C1].", "from": ["C1", "C2"]},
                {"text": "An invented sentence.", "from": ["C9"]},
                {"text": "Nobody said this.", "from": []}]})
        if system == answer._PART_SYSTEM:
            return json.dumps({"findings": [{"id": "C1", "backs": "part", "part": "mortality fell"},
                                            {"id": "C2", "backs": "none"}]})
        return _fake_model("{}")(system, user, max_tokens)
    monkeypatch.setattr(answer, "_complete", complete)
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)])
    assert [c["claim"] for c in r["overview"]] == ["Not settled: mortality fell by 21% in one paper."]
    first = r["overview"][0]
    assert first["status"] == "GROUNDED" and {s["paper"] for s in first["sources"]} == {1}
    assert first["sources"][0]["part"] == "mortality fell" and first["unsourced_numbers"] == ["21"]
    assert all(c["claim"] != first["claim"] for c in r["claims"])


def test_short_answer_grows_with_the_evidence():
    assert [answer.overview_sentences(n) for n in (2, 10, 15, 21, 40)] == [5, 5, 6, 7, 8]


def test_draft_and_findings_go_out_with_progress_but_not_in_the_result(monkeypatch):
    def complete(system, user, max_tokens=1500):
        if system == answer._DRAFT_SYSTEM:
            assert "PASSAGES:" in user
            return json.dumps({"answer": "Quick unchecked answer [P1]."})
        return _fake_model("{}")(system, user, max_tokens)
    monkeypatch.setattr(answer, "_complete", complete)
    seen = []
    r = answer.ask_many("Did mortality fall with metformin?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)],
                        progress=seen.append)
    assert seen[0]["stage"] == "draft" and "draft" not in seen[0]
    assert all(p["draft"]["answer"] == "Quick unchecked answer [P1]." for p in seen[1:])
    assert seen[1]["findings"] == [] and seen[2]["findings"] and seen[2]["findings"][0]["paper"] == 1
    assert "draft" not in r and "findings" not in r


def test_draft_failing_or_finding_nothing_changes_nothing(monkeypatch):
    def complete(system, user, max_tokens=1500):
        if system == answer._DRAFT_SYSTEM:
            raise TimeoutError
        return _fake_model("{}")(system, user, max_tokens)
    monkeypatch.setattr(answer, "_complete", complete)
    seen = []
    answer.ask_many("Did mortality fall with metformin?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)],
                    progress=seen.append)
    assert seen[-1].get("draft") is None
    assert answer._draft("zebra quokka", [_paper("Trial A", _A_TEXT)]) is None


def test_draft_passages_are_spread_across_papers_and_skip_reference_lists():
    paper = lambda text: {"fetched": {"full_text": text}}
    long_paper = " ".join(f"Iron limits growth in region {i}. " * 20 + "." for i in range(8))
    refs = "Smith et al. (2001) Iron limits. Jones et al. (2002) Iron growth. Lee et al. (2003) Iron."
    picked = answer._draft_passages("does iron limit growth", [paper(long_paper), paper("Iron limits growth here."), paper(refs)])
    assert sum(n == 1 for n, _ in picked) == answer.DRAFT_PER_PAPER
    assert any(n == 2 for n, _ in picked) and not any(n == 3 for n, _ in picked)


def test_merge_batches_keep_a_papers_findings_together():
    found = [(n, "x", []) for n in (1, 1, 1, 2, 2, 3, 3, 3)]
    items = [("x", {i}) for i in range(len(found))]
    parts = answer._batches(items, found, 4)
    assert [[min(found[j][0] for j in it[1]) for it in p] for p in parts] == [[1, 1, 1], [2, 2], [3, 3, 3]]


def test_ask_many_drops_findings_about_the_paper_itself(monkeypatch):
    def complete(system, user, max_tokens=1500):
        if system == answer._MERGE_SYSTEM:
            return "{}"
        return json.dumps({"claims": [
            {"claim": "The study does not explicitly state where mortality fell.",
             "quotes": ["Metformin lowered all-cause mortality by 12%"]},
            {"claim": "Mortality fell by 12%.", "quotes": ["Metformin lowered all-cause mortality by 12%"]}]})
    monkeypatch.setattr(answer, "_complete", complete)
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Trial A2", _A_TEXT)])
    assert [c["claim"] for c in r["claims"]] == ["Mortality fell by 12%."] * 2


def test_ask_many_drops_aims_and_predictions_but_keeps_results(monkeypatch):
    q = "Metformin lowered all-cause mortality by 12%"
    def complete(system, user, max_tokens=1500):
        if system == answer._MERGE_SYSTEM:
            return "{}"
        return json.dumps({"claims": [
            {"claim": "Metformin was predicted to lower mortality.", "quotes": [q]},
            {"claim": "The study investigated whether metformin affects four indicators of aging.", "quotes": [q]},
            {"claim": "The study examined metformin and found mortality fell by 12%.", "quotes": [q]}]})
    monkeypatch.setattr(answer, "_complete", complete)
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Trial A2", _A_TEXT)])
    assert [c["claim"] for c in r["claims"]] == ["The study examined metformin and found mortality fell by 12%."] * 2


# --- disk cache + sidecar --------------------------------------------------------------

def test_store_roundtrip_skips_failed_fetch(tmp_path, monkeypatch):
    monkeypatch.setattr(store.config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(store, "_conn", None)
    store.enable()
    store.put("10.1/x", {"source": "pmc_bioc", "full_text": "t"})
    store.put("10.1/none", {"source": "none"})
    assert store.get("10.1/X")["full_text"] == "t"
    assert store.get("10.1/none") is None
    monkeypatch.setattr(store, "_conn", None)


def test_sidecar_requires_token_and_runs_plan_job(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from worth_your_read import sidecar
    monkeypatch.setattr(store.config, "DATA_DIR", str(tmp_path))
    c = TestClient(sidecar.app)
    assert c.get("/health").status_code == 401
    h = {"X-WYR-Token": sidecar.token()}
    assert c.get("/health", headers=h).json()["ok"] is True
    assert c.post("/jobs", json={"kind": "nope"}, headers=h).status_code == 400
    job = c.post("/jobs", json={"kind": "plan", "args": {"question": "Does metformin slow aging?"}},
                 headers=h).json()
    for _ in range(50):
        j = c.get(f"/jobs/{job['job_id']}", headers=h).json()
        if j["status"] in ("done", "error"):
            break
    assert j["status"] == "done" and j["result"]["mode"] == "clarify"


# --- locating quotes on the page -----------------------------------------------------

def test_find_span_exact_fuzzy_and_missing():
    toks = "the smaller the studies conducted in a field the less likely findings are true".split()
    q = "smaller the studies conducted in a field".split()
    assert library._find_span(q, toks) == (1, 8)
    # one word differs (extraction noise) -> still found by the fuzzy window
    assert library._find_span("smaller the studys conducted in a field".split(), toks) is not None
    assert library._find_span("nothing like this appears here".split(), toks) is None


def test_locate_quotes_without_pdf_reports_not_found(tmp_path, monkeypatch):
    monkeypatch.setenv("WYR_ZOTERO_DIR", str(tmp_path))
    assert library.locate_quotes(["any quote here"], attachment_key="NOPE") == \
        [{"text": "any quote here", "found": False}]


# --- research snowball (fake citation graph, no network) -----------------------------

from worth_your_read import research

_TOPIC = "statistical power and false positive research findings"
_GRAPH = {   # id: (title, refs, cited_by)
    "A": ("Statistical power and false positive research findings", ["C", "D"], []),
    "B": ("Why false positive findings dominate underpowered research", [], ["E"]),
    "C": ("Low statistical power undermines research findings reliability", ["F"], []),
    "D": ("A history of the printing press in Europe", [], []),
    "E": ("Replication shows false positive rates rise with low power", [], []),
    "F": ("Power analysis and the false positive rate of published findings", [], []),
}


def _w(i):
    t, refs, _ = _GRAPH[i]
    return {"id": i, "doi": f"10.1/{i.lower()}", "title": t, "year": 2020, "cited_by": 1,
            "type": "article", "is_oa": True, "retracted": False, "abstract": t, "refs": list(refs)}


@pytest.fixture
def fake_graph(monkeypatch):
    monkeypatch.setattr(research, "seed_works", lambda q, dois, n, queries=None: [_w("A"), _w("B"), _w("D")])
    monkeypatch.setattr(research, "search_queries", lambda q, tried=None: [] if tried else ["q"])
    monkeypatch.setattr(research, "fetch_works", lambda ids=(), dois=(): [_w(i) for i in ids if i in _GRAPH])
    # Batched like OpenAlex: works citing any of the ids; a citing work's own
    # reference list says which of them it cites.
    monkeypatch.setattr(research, "fetch_citing",
                        lambda ids, k: [{**_w(c), "refs": _w(c)["refs"] + [pid]}
                                        for pid in ids for c in _GRAPH[pid][2]])
    # The "model": relevant unless it's about printing presses.
    return lambda q, papers: {i for i, p in enumerate(papers) if "printing" not in p["title"]}


def test_snowball_follows_refs_and_citations_until_exhausted(fake_graph):
    seen_progress = []
    r = research.snowball(_TOPIC, screen=fake_graph, progress=seen_progress.append)
    ids = [p["id"] for p in r["papers"]]
    assert set(ids) == {"A", "B", "C", "E", "F"}          # D screened out
    assert r["stopped"] == "exhausted"
    by = {p["id"]: p for p in r["papers"]}
    assert by["C"]["round"] == 1 and by["F"]["round"] == 2  # paper -> ref -> paper -> ref
    assert by["E"]["via"] == [{"from": "B", "rel": "cites"}]
    assert by["F"]["via"] == [{"from": "C", "rel": "referenced by"}]
    assert [x["accepted"] for x in r["rounds"]][-1] == 0      # last round found nothing new
    assert seen_progress and seen_progress[0]["stage"] == "seeds"


def test_snowball_reports_cap_instead_of_exhaustion(fake_graph):
    r = research.snowball(_TOPIC, screen=fake_graph, max_papers=3)
    assert r["stopped"] == "max_papers" and len(r["papers"]) == 3
    assert "cap" in r["summary"]


def test_snowball_admits_heavily_cocited_paper_with_low_model_score(fake_graph, monkeypatch):
    # G is referenced by A, B, C and F (4 accepted papers) but the model rates it 1.
    for k in "ABCF":
        _GRAPH[k][1].append("G") if k != "B" else _GRAPH["B"][2].append("G")
    _GRAPH["G"] = ("Targeting aging with a drug: trial rationale", [], [])
    try:
        screen = lambda q, ps: {i: (1 if p["id"] == "G" else 0 if "printing" in p["title"] else 3)
                                for i, p in enumerate(ps)}
        r = research.snowball(_TOPIC, screen=screen)
        assert "G" in {p["id"] for p in r["papers"]}
    finally:
        for k in "ACF":
            _GRAPH[k][1].remove("G")
        _GRAPH["B"][2].remove("G")
        del _GRAPH["G"]


def test_chain_of_weak_matches_is_not_followed_forever(fake_graph, monkeypatch):
    # A -> C -> F -> H, every paper rated 2 (related, not the question itself):
    # C is 1 hop from the seeds and expanded; F (2 hops, one citation link) is set
    # aside, so H is never fetched.
    _GRAPH["F"][1].append("H")
    _GRAPH["H"] = ("Power and false positive findings in a further field", ["I"], [])
    _GRAPH["I"] = ("Power and false positive findings, further still", [], [])
    try:
        screen = lambda q, ps: {i: (0 if "printing" in p["title"] else 2) for i, p in enumerate(ps)}
        r = research.snowball(_TOPIC, screen=screen)
        by = {p["id"]: p for p in r["papers"]}
        assert by["C"]["hops"] == 1 and "F" not in by and "H" not in by
        assert r["stopped"] == "exhausted" and "set aside" in r["summary"]
    finally:
        _GRAPH["F"][1].remove("H")
        del _GRAPH["H"], _GRAPH["I"]


def test_duplicate_records_and_correction_notices_are_collapsed(fake_graph, monkeypatch):
    # OpenAlex holds A again as a reprint (A2) plus a correction notice (A3).
    _GRAPH["A2"] = (_GRAPH["A"][0], [], [])
    _GRAPH["A3"] = ("Correction: " + _GRAPH["A"][0], [], [])
    _GRAPH["C"][1].extend(["A2", "A3"])
    try:
        r = research.snowball(_TOPIC, screen=fake_graph)
        ids = {p["id"] for p in r["papers"]}
        assert "A" in ids and not {"A2", "A3"} & ids
    finally:
        _GRAPH["C"][1].remove("A2"); _GRAPH["C"][1].remove("A3")
        del _GRAPH["A2"], _GRAPH["A3"]


def test_semantic_score_relates_synonyms_that_word_overlap_misses():
    from worth_your_read import semantic
    if not semantic.available():
        pytest.skip("scikit-learn not installed")
    docs = ["Metformin reduces all-cause mortality and diseases of ageing in older adults",
            "Metformin lowers all-cause mortality in an ageing cohort followed for a decade",
            "Metformin inhibits melanoma cell growth through autophagy",
            "A history of the printing press in Europe"]
    query = "Does metformin extend lifespan? " + docs[0]
    s = semantic.semantic_scores(query, docs[1:])
    assert s[0] > s[1] > s[2] and all(0 <= x <= 1 for x in s)


def test_snowball_same_result_with_semantic_stage_or_word_overlap(fake_graph):
    from worth_your_read import semantic
    runs = [research.snowball(_TOPIC, screen=fake_graph, semantic=False)]
    if semantic.available():
        runs.append(research.snowball(_TOPIC, screen=fake_graph, semantic=True))
    for r in runs:
        assert {p["id"] for p in r["papers"]} == {"A", "B", "C", "E", "F"}


def test_rate_limit_is_never_reported_as_exhausted(fake_graph, monkeypatch):
    from worth_your_read import discover
    def limited(ids, k):
        raise discover.RateLimited("https://api.openalex.org/works", 1200)
    monkeypatch.setattr(research, "fetch_citing", limited)
    # The switch to Semantic Scholar re-keys the frontier there; offline, that
    # call must not reach the network (a real 429 replaced the retry time in CI).
    monkeypatch.setattr(research, "_s2_rekey", lambda papers: None)
    r = research.snowball(_TOPIC, screen=fake_graph)
    assert r["stopped"] == "rate_limited" and r["retry_after"] == 1200
    assert "exhausted" not in r["summary"].lower() and "20 min" in r["summary"]
    assert {p["id"] for p in r["papers"]} >= {"A", "B"}      # partial results kept


def test_failed_requests_mark_search_incomplete(fake_graph, monkeypatch):
    def flaky(ids=(), dois=()):
        research._errors.append("HTTPError: 500")
        return [_w(i) for i in ids if i in _GRAPH]
    monkeypatch.setattr(research, "fetch_works", flaky)
    r = research.snowball(_TOPIC, screen=fake_graph)
    assert r["stopped"] == "incomplete"


def test_unfaithful_keeps_problems_and_drops_words_not_in_the_sentence(monkeypatch):
    seen = {}
    def complete(system, user, max_tokens=1500):
        seen["user"] = user
        return json.dumps({"problems": [
            {"words": "in placebo trials, RR 0.94", "why": "0.94 is across all trials"},
            {"words": "another study", "why": "same paper"},
            {"words": "made up words", "why": "not in the sentence"},
            {"words": "x", "why": ""}]})
    monkeypatch.setattr(answer, "_complete", complete)
    found = [(1, "RR 0.94 across all trials", []), (1, "RR 0.91 in placebo trials", [])]
    chosen = [{"label": "Smith 2020 — Metformin trials"}]
    probs = answer._unfaithful("In placebo trials, RR 0.94 and 0.91; another study agreed.", found, {0, 1}, chosen)
    assert probs == [{"words": "", "why": "0.94 is across all trials"},
                     {"words": "another study", "why": "same paper"},
                     {"words": "", "why": "not in the sentence"}]
    assert "C1 (Smith 2020) RR 0.94" in seen["user"] and "C2 (Smith 2020)" in seen["user"]
    monkeypatch.setattr(answer, "_complete", lambda *a, **k: "not json")
    assert answer._unfaithful("x", found, {0}, chosen) == []


def test_a_sentence_naming_more_studies_than_it_cites_is_flagged():
    s = "One meta-analysis found a benefit; another study found no effect, and another study found harm."
    assert answer._more_studies_than_papers(s, 1)[0]["words"] == "another study found"
    assert answer._more_studies_than_papers(s, 3) == []
    assert answer._more_studies_than_papers("Requiring replication in a second study reduces false positives.", 1) == []


def test_ask_many_flags_merged_sentences_that_say_more_than_their_findings(monkeypatch):
    merge = json.dumps({"claims": [
        {"claim": "Mortality fell by 21%; another study found longer life.", "from": ["C1", "C2"]}]})
    fake = _fake_model(merge)
    def complete(system, user, max_tokens=1500):
        if system == answer._FAITHFUL_SYSTEM:
            return json.dumps({"problems": [{"words": "by 21%", "why": "the finding says 12%"},
                                            {"words": "longer life", "why": "the finding says users lived longer"}]})
        if system == answer._PART_SYSTEM:
            return json.dumps({"findings": [{"id": "C1", "backs": "part"}, {"id": "C2", "backs": "part"}]})
        return fake(system, user, max_tokens)
    monkeypatch.setattr(answer, "_complete", complete)
    seen = []
    r = answer.ask_many("Does metformin extend life?", [_paper("Trial A", _A_TEXT), _paper("Cohort B", _B_TEXT)],
                        progress=seen.append)
    first = r["claims"][0]
    assert first["unsourced_numbers"] == ["21"]
    # the number guard already flags 21: no second warning for it; two papers, so "another study" is fine
    assert first["problems"] == [{"words": "longer life", "why": "the finding says users lived longer"}]
    assert "wording" in [p["stage"] for p in seen]


def test_last_places_go_to_the_most_cited_of_the_next_papers():
    papers = [{"cited_by": c} for c in (5, 0, 1, 900, 3, 50, 7, 10_000)]
    order = list(range(8))                      # by relevance
    # 4 to read: 3 by relevance, 1 by citations among the next 3 (paper 3, not 7, which ranks past the pool)
    assert answer._choose(order, papers, 4)[:4] == [0, 1, 2, 3]
    assert answer._choose(order, papers, 8) == order
    assert answer._choose([2, 0, 1], [{}, {}, {}], 2) == [2, 0, 1]   # no counts: relevance alone
    chosen = answer._choose(order, [{"cited_by": c} for c in (5, 0, 1, 0, 900, 3, 50, 7)], 4)
    assert chosen[:4] == [0, 1, 2, 4] and sorted(chosen) == order


def test_reviews_do_not_take_the_places_given_by_citations():
    papers = [{"cited_by": 1}, {"cited_by": 1}, {"cited_by": 1}, {"cited_by": 9000, "review": True},
              {"cited_by": 50}, {"cited_by": 2}, {"cited_by": 0}, {"cited_by": 0}]
    assert answer._choose(list(range(8)), papers, 4)[:4] == [0, 1, 2, 4]


def test_merged_claims_are_put_to_the_vote_of_the_other_papers(monkeypatch):
    texts = {"A": "OCP binds the phycobilisome through its C-terminal domain.",
             "B": "The N-terminal domain of OCP binds the phycobilisome core.",
             "C": "Cross-linking places the N-terminal domain of OCP in the phycobilisome core.",
             "D": "OCP binds the phycobilisome core through its N-terminal domain, as reviewed.",
             "E": "Strong blue-green light converts OCP to its active red form."}

    def complete(system, user, max_tokens=1500):
        if system == answer._MERGE_SYSTEM:
            return json.dumps({"claims": [{"claim": "OCP binds the phycobilisome via its C-terminal domain.",
                                           "from": ["C1"]},
                                          {"claim": "Light converts OCP to its red form.", "from": ["C5"]}]})
        if system == answer._VOTE_SYSTEM:
            listing = user.split("FINDINGS:\n")[1].splitlines()
            if "C-terminal" in user.split("FINDINGS:")[0]:
                return json.dumps({"findings": [{"id": f"F{k}", "says": "contradicts" if "N-terminal" in line
                                                 else "unrelated"} for k, line in enumerate(listing, 1)]})
            return json.dumps({"findings": [{"id": f"F{k}", "says": "agrees" if "red form" in line else "unrelated"}
                                            for k, line in enumerate(listing, 1)]})
        if system == answer._OVERVIEW_SYSTEM:
            assert "C-terminal" not in user                      # an outvoted claim stays out of the short answer
            return json.dumps({"sentences": []})
        for key, text in texts.items():
            if text in user:
                return json.dumps({"claims": [{"claim": text.rstrip("."), "quotes": [text.rstrip(".")]}]})
        return "{}"
    monkeypatch.setattr(answer, "_complete", complete)
    papers = [_paper(k, t) for k, t in texts.items()]
    papers[3]["review"] = True
    papers.append(_paper("F", "Blue-green light turns OCP into the red form."))
    texts["F"] = "Blue-green light turns OCP into the red form."
    r = answer.ask_many("How does OCP quench?", papers)
    light, terminal = r["claims"][0], r["claims"][1]
    assert terminal["claim"].startswith("OCP binds") and terminal["vote"]["outvoted"]
    # the review contradicts too, but doesn't vote
    assert terminal["vote"]["against"] == [2, 3, 4] and terminal["vote"]["votes"] == [1, 2]
    assert {s["paper"] for s in terminal["against"]} == {2, 3, 4}
    # a finding from another paper that agrees now backs the claim
    assert light["vote"]["papers"] == [5, 6] and not light["vote"]["outvoted"]
    assert {s["paper"] for s in light["sources"]} == {5, 6}



def test_a_quote_shown_as_the_papers_words_must_be_word_for_word():
    hay = judge._norm_alnum("OCP binds the core of the phycobilisome. The C-terminal domain regulates it.")
    assert answer._verbatim("OCP binds the core of the phycobilisome", hay)
    assert answer._verbatim("OCP binds the core ... the C-terminal domain regulates it.", hay)
    # a true start with changed words after it, or one word slipped in, is not the paper's text
    assert not answer._verbatim("OCP binds the core of the phycobilisome via its N-terminal domain", hay)
    assert not answer._verbatim("OCP binds the core and of the phycobilisome", hay)
    assert not answer._verbatim("OCP binds the core ... and the N-terminal domain", hay)
    # a part of a word is not a word
    assert not answer._verbatim("CP binds the core of the phyco", hay)


def test_call_log_names_the_step_and_its_tokens(tmp_path, monkeypatch):
    import io, json as _json, urllib.request
    reply = {"message": {"content": '{"point": "C-terminal", "findings": []}', "thinking": "hm"},
             "prompt_eval_count": 900, "prompt_eval_duration": 2e9, "eval_count": 40,
             "eval_duration": 1e9, "load_duration": 0}
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(_json.dumps(reply).encode()))
    log = tmp_path / "calls.jsonl"
    monkeypatch.setattr(answer.config, "USE_OLLAMA", True)
    monkeypatch.setattr(answer.config, "CALL_LOG", str(log))
    found = [(1, "OCP binds via the C-terminal domain", ["q"]), (2, "OCP binds via the C-terminal domain too", ["q"])]
    answer._vote("OCP binds the phycobilisome via its C-terminal domain", found, {0})
    row = _json.loads(log.read_text().splitlines()[0])
    assert row["step"] == "_vote" and row["prompt_tokens"] == 900 and row["out_tokens"] == 40
    assert row["out_s"] == 1.0 and row["thinking"] == "hm" and "C-terminal" in row["reply"]
    # off by default: nothing written
    monkeypatch.setattr(answer.config, "CALL_LOG", "")
    answer._vote("OCP binds the phycobilisome via its C-terminal domain", found, {0})
    assert len(log.read_text().splitlines()) == 1


def test_thinking_can_be_on_for_some_steps_only(monkeypatch):
    import io, json as _json, urllib.request
    sent = []

    def fake(req, **k):
        sent.append(_json.loads(req.data))
        return io.BytesIO(_json.dumps({"message": {"content": "{}"}}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setattr(answer.config, "USE_OLLAMA", True)
    monkeypatch.setattr(answer.config, "OLLAMA_THINK", False)
    monkeypatch.setattr(answer.config, "OLLAMA_THINK_STEPS", {"_merge"})
    found = [(1, "OCP binds via the C-terminal domain", ["q"]), (2, "OCP binds via the C-terminal domain too", ["q"])]
    answer._vote("OCP binds the phycobilisome via its C-terminal domain", found, {0})
    answer._merge("q?", [{"label": "a"}, {"label": "b"}], found, [(found[0][1], {0}), (found[1][1], {1})])
    assert [b["think"] for b in sent] == [False, True]
    assert sent[1]["options"]["num_predict"] == 2000 + answer.config.OLLAMA_THINK_TOKENS


def test_a_loosely_matched_quote_counts_but_is_marked_a_close_match():
    exact = judge.finalize(_supported(), _fetched(), "claims are likely false")
    assert exact["evidence"][0]["close_match"] is False and exact["aspects"][0]["close_match"] is False
    # a true start with other words after it: still evidence, but not the paper's wording
    loose = QUOTE + " in almost every field of modern biomedical science today"
    r = judge.finalize(_supported(loose), _fetched(), "claims are likely false")
    assert r["evidence"][0]["close_match"] is True and r["aspects"][0]["close_match"] is True
    from worth_your_read import render
    assert "close match" in render.render_card(dict(r, resolved={}, claim="c", reference="r"))


def test_vote_and_support_read_the_short_replies(monkeypatch):
    found = [(1, "OCP binds via its N-terminal domain", ["q1"]),
             (2, "The N-terminal domain binds the core", ["q2"]),
             (3, "Light turns OCP red", ["q3"])]
    monkeypatch.setattr(answer, "_complete", lambda s, u, max_tokens=0: json.dumps(
        {"point": "domain", "agrees": ["F1"], "contradicts": []}))
    agree, against = answer._vote("OCP binds via its N-terminal domain", found, {0})
    assert agree == {1} and against == set()
    monkeypatch.setattr(answer, "_complete", lambda s, u, max_tokens=0: json.dumps(
        {"all": ["C1"], "part": [{"id": "C2", "part": "binds the core"}]}))
    keep, parts = answer._supporting_parts("OCP binds the core and turns red", found, {0, 1, 2})
    assert keep == {0, 1} and parts == {1: "binds the core"}


def test_auto_passes_rejudge_only_borderline_results(monkeypatch):
    import asyncio
    from worth_your_read import server
    calls = []

    def fake(results):
        async def run(ctx, claim, fetched):
            calls.append(1)
            return dict(results[len(calls) - 1], judge_backend="api")
        return run
    monkeypatch.setattr(server, "_run_judge", fake([{"verdict": "SUPPORTED", "band": "High", "confidence": 0.9}]))
    assert asyncio.run(server._judge_consistent(None, "c", {}, 0))["verdict"] == "SUPPORTED" and len(calls) == 1
    calls.clear()
    monkeypatch.setattr(server, "_run_judge", fake([{"verdict": "OVERSTATED", "band": "Med", "confidence": 0.6},
                                                    {"verdict": "SUPPORTED", "band": "High", "confidence": 0.8},
                                                    {"verdict": "OVERSTATED", "band": "Med", "confidence": 0.6}]))
    r = asyncio.run(server._judge_consistent(None, "c", {}, 0))
    assert len(calls) == 3 and r["verdict"] == "OVERSTATED" and r["passes"] == 3


def test_ask_summary_lists_claims_with_their_papers():
    from worth_your_read import render
    r = {"question": "How does OCP quench?",
         "overview": [{"claim": "OCP binds the core.", "sources": [{"paper": 2}]}],
         "claims": [{"claim": "OCP binds the core.", "status": "GROUNDED", "sources": [{"paper": 2}],
                     "against": [{"paper": 1}], "unsourced_numbers": []},
                    {"claim": "It takes 5 s.", "status": "UNGROUNDED", "sources": [], "unsourced_numbers": ["5"]}],
         "papers": [{"n": 1, "label": "A", "used": False}, {"n": 2, "label": "B", "used": True}],
         "skipped": [], "not_addressed": []}
    text = render.ask_summary(r)
    assert "OCP binds the core. [2] — disputed by [1]" in text
    assert "no quote backs this" in text and "numbers not in any quote: 5" in text
    assert "1. A (nothing used)" in text


def test_echoed_ids_are_stripped_even_with_a_stray_word():
    assert answer._strip_ids("OCP senses light [P1, P2, P4, P37, P3 imprints].") == "OCP senses light."
    assert answer._strip_ids("OCP senses light (C1, C2) [G3].") == "OCP senses light."
    # a bracket that isn't a list of ids stays
    assert answer._strip_ids("OCP binds [the core] here") == "OCP binds [the core] here"
    assert answer._strip_ids("Levels rose [P1 vs P2 in Table 3]") == "Levels rose [P1 vs P2 in Table 3]"


def test_ranked_groups_paraphrases_ranks_by_papers_and_avoids_repeats():
    from worth_your_read import answer
    found = [(1, "GPX4 loss drives ferroptosis", []), (2, "Losing GPX4 causes ferroptosis", []),
             (3, "GPX4 inactivation triggers ferroptosis", []), (1, "NCOA4 degrades ferritin", []),
             (2, "Ferroptosis needs iron", [])]
    vecs = [[1, 0, 0], [0.99, 0.141, 0], [0.98, 0.199, 0], [0, 1, 0], [0.6, 0, 0.8]]
    groups = answer._rank_groups(found, vecs, [0.6, 0.6, 0.53], top=3)
    assert groups[0] == [0, 1, 2]                   # three papers say it
    assert sorted(map(tuple, groups[1:])) == [(3,), (4,)]


def test_ranked_writes_one_sentence_per_group_and_keeps_skipped_findings(monkeypatch):
    from worth_your_read import answer
    found = [(1, "GPX4 loss drives ferroptosis", ["q1"]), (2, "Losing GPX4 causes ferroptosis", ["q2"]),
             (1, "NCOA4 degrades ferritin", ["q3"])]
    monkeypatch.setattr(answer, "_embed", lambda texts: [[1, 0], [1, 0], [0.99, 0.141], [0, 1]])
    monkeypatch.setattr(answer, "_complete",
                        lambda system, user, **k: '{"claims": [{"group": "G1", "claim": "GPX4 loss drives ferroptosis [P1, P2]."}]}')
    monkeypatch.setattr(answer, "_supporting_parts", lambda text, found, ids: (ids, {}))
    out, gaps, cut = answer._combine_ranked("How?", [{}, {}], found, lambda **k: None)
    assert [(t, ids) for t, ids, _ in out] == [("GPX4 loss drives ferroptosis.", {0, 1}),
                                               ("NCOA4 degrades ferritin", {2})]


def test_ranked_falls_back_to_the_merge_without_embeddings(monkeypatch):
    from worth_your_read import answer
    monkeypatch.setattr(answer, "_embed", lambda texts: None)
    monkeypatch.setattr(answer, "_combine_merge", lambda *a, **k: ("merged", [], False))
    assert answer._combine_ranked("How?", [], [(1, "x", [])], lambda **k: None) == ("merged", [], False)


# --- MCP result contract (render.py header): every tool leads with summary + card

def _fake_verdict(claim, ref, verdict="SUPPORTED", conf=0.8):
    from worth_your_read import server
    r = {"verdict": verdict, "confidence": conf, "band": "High", "claim": claim,
         "reference": ref, "resolved": {"title": "T " + ref, "doi": ref},
         "aspects": [], "evidence": [{"quote": "q", "close_match": True}],
         "rationale": "Because.", "has_fulltext": True, "citation_ok": True,
         "judge_backend": "api", "claim_aspects_unmet": []}
    return server._finish(r)


@pytest.fixture
def offline_server(monkeypatch):
    import asyncio
    from worth_your_read import server

    async def fake_verify(claim, reference, expected_title="", ctx=None, evidence_text="", passes=1):
        return _fake_verdict(claim, reference, "SUPPORTED" if "good" in reference else "OVERSTATED", 0.7)
    cands = [{"doi": "10.1/good1", "title": "Good one", "year": 2020, "venue": "J",
              "citations": 5, "providers": ["openalex"], "_score": 1.0},
             {"doi": "10.1/meh", "title": "Meh", "year": 2019, "providers": ["crossref"], "_score": 0.5}]
    monkeypatch.setattr(server, "_verify", fake_verify)
    monkeypatch.setattr(server._discover, "discover_sources", lambda q, n=3, **k: [dict(c) for c in cands])
    monkeypatch.setattr(server._discover, "triage", lambda claim, cs, keep=5: cs[:keep])
    monkeypatch.setattr(server, "_run_revise", lambda *a: asyncio.sleep(0, result=None))
    return server


def test_every_tool_result_has_a_summary_and_a_card(offline_server, monkeypatch):
    import asyncio
    server = offline_server
    run = asyncio.run
    results = {
        "verify_claim": run(server.verify_claim("c", "10.1/good1")),
        "score_answer": run(server.score_answer([{"claim": "c", "reference": "10.1/good1"}])),
        "revise_claim": run(server.revise_claim("c", "10.1/meh", max_rounds=1)),
        "suggest_sources": run(server.suggest_sources("c", exclude="10.1/meh")),
        "find_sources": server.find_sources("c"),
        "plan_search": server.plan_search("Does X help Y?"),
        "plan_search(answers)": server.plan_search("Does X help Y?", {"study_type": "RCT"}),
    }
    monkeypatch.setattr(server._audit, "run_audit", lambda *a, **k: asyncio.sleep(0, result={
        "paper": {"title": "P"}, "section": "introduc", "available": False, "claims": [],
        "note": "No open-access full text."}))
    results["audit_paper"] = run(server.audit_paper("10.1/x"))
    monkeypatch.setattr(server, "ask_across", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    results["ask_papers"] = run(server.ask_papers("q?"))
    for name, r in results.items():
        assert isinstance(r.get("summary"), str) and r["summary"], name
        assert isinstance(r.get("card"), str) and r["card"], name

    assert results["suggest_sources"]["suggested"][0]["doi"] == "10.1/good1"
    assert "Found 1 supporting source(s)" in results["suggest_sources"]["summary"]
    assert results["find_sources"]["count"] == 2 and "Good one" in results["find_sources"]["card"]
    rv = results["revise_claim"]
    assert rv["verdict"] == "SUPPORTED" and rv["support_count"] == 1 and rv["added_refs"] == ["10.1/good1"]
    assert "found by search" in rv["card"] and rv["verification"]["reference"] == "10.1/meh"
    assert results["audit_paper"]["summary"] == "No open-access full text."
    assert results["ask_papers"]["summary"] == "Couldn't answer: boom"


def test_labels_come_from_render_constants():
    from worth_your_read import render
    r = _fake_verdict("c", "10.1/x", "SUPPORTED")
    assert render.CLOSE_MATCH in r["card"]
    assert render.VERDICT_BADGE["SUPPORTED"] in r["card"]
    assert r["summary"].endswith(render.VERDICT_MEANING["SUPPORTED"] + ".")
    wrong = dict(r, citation_ok=False, retracted=False)
    assert render.WRONG_PAPER in render.render_card(wrong)
    assert render.WRONG_PAPER_WARNING in render.summary(wrong)
    assert render.RETRACTED in render.verdict_html(dict(r, retracted=True))
    ask = {"question": "q", "claims": [{"claim": "x", "status": "UNGROUNDED", "sources": [],
                                        "unsourced_numbers": ["5"]}],
           "papers": [{"n": 1, "label": "A", "used": False, "abstract_only": True}]}
    text = render.ask_summary(ask)
    for label in (render.NO_QUOTE, render.UNSOURCED_NUMBERS, render.ABSTRACT_ONLY, render.NOTHING_USED):
        assert label in text
    s = {"grade": "F", "overall_confidence": 0.0, "n_claims": 0, "counts": {}, "worth_your_read": []}
    assert render.NO_SOURCES in render.render_scorecard(s) and render.NO_SOURCES in render.scorecard_html(s)


def test_pdf_links_lists_links_and_marks_paywalled(monkeypatch):
    from worth_your_read import render, server
    meta = {"10.1/oa": {"doi": "10.1/oa", "pmcid": "PMC1", "title": "Open", "year": 2020},
            "10.1/closed": {"doi": "10.1/closed", "pmcid": None, "title": "Closed", "year": 2019},
            "nonsense": {"doi": None, "error": "No DOI could be resolved"}}
    monkeypatch.setattr(server._resolve, "resolve", lambda ref: meta[ref])
    monkeypatch.setattr(server._fetch, "_oa_pdf_urls",
                        lambda doi, publisher_links=True: ["https://x.org/a.pdf"] if doi == "10.1/oa" else [])
    out = server.pdf_links(["10.1/oa", "10.1/closed", "nonsense", " "])
    assert (out["count"], out["found"]) == (3, 1)
    oa, closed, bad = out["papers"]
    assert oa["pdf_urls"] == ["https://x.org/a.pdf"]
    assert oa["pages"] == ["https://doi.org/10.1/oa", "https://pmc.ncbi.nlm.nih.gov/articles/PMC1/"]
    assert closed["pdf_urls"] == [] and bad["error"]
    assert render.NO_OA_PDF in out["card"] and "1 of 3" in out["summary"]


def test_deep_search_trims_papers_and_groups_card(monkeypatch):
    import asyncio
    from worth_your_read import server
    fake = {"papers": [
        {"doi": "10.1/a", "title": "Direct", "year": 2020, "relevance": 3, "round": 1, "abstract": "x" * 900},
        {"doi": "10.1/b", "title": "Support", "year": 2019, "relevance": 2, "round": 2},
        {"doi": "10.1/c", "title": "Core", "year": 2001, "relevance": 3, "cited_core": True, "round": 2}],
        "rounds": [{}, {}, {}], "stopped": "exhausted", "seen": 40,
        "summary": "3 relevant papers over 2 round(s). Search exhausted."}
    seen = {}
    monkeypatch.setattr(server._research, "snowball",
                        lambda q, **kw: seen.update(kw) or fake)
    out = asyncio.run(server.deep_search("q?", max_rounds=50, max_papers=9999, summarize=False))
    assert "answer" not in out
    assert seen["max_rounds"] == 8 and seen["max_papers"] == 200
    assert out["count"] == 3 and out["rounds"] == 2 and "abstract" not in out["papers"][0]
    card = out["card"]
    assert card.index("Directly on the question") < card.index("- Direct (") < card.index("Supporting evidence")
    assert "Cited core" in card and "Your seed papers" not in card


def test_complete_sends_ollama_prefixed_model_to_ollama(monkeypatch):
    calls = []
    monkeypatch.setattr(answer._judge, "_ollama_chat",
                        lambda s, u, num_predict=None, model="": calls.append(model) or "{}")
    monkeypatch.setattr(answer.config, "USE_OLLAMA", False)
    assert answer._complete("sys", "user", model="ollama:gemma4:26b") == "{}"
    assert calls == ["gemma4:26b"]


def test_snowball_reports_failed_screening_instead_of_exhaustion(fake_graph):
    def broken(q, papers):
        raise TimeoutError("model timed out")
    r = research.snowball(_TOPIC, screen=broken)
    assert r["stopped"] == "screen_failed"
    assert "keywords only" in r["summary"] and "TimeoutError" in r["errors"][0]


def test_search_queries_from_model_and_fallback(monkeypatch):
    monkeypatch.setattr(research, "_complete", lambda *a, **kw:
                        '{"queries": ["older adults form completion errors", "x", "age differences survey item nonresponse"]}')
    assert research.search_queries("What error rates do adults 65+ show on forms?") == [
        "older adults form completion errors", "age differences survey item nonresponse"]
    def no_model(*a, **kw):
        raise RuntimeError("No API/Bedrock credentials configured.")
    monkeypatch.setattr(research, "_complete", no_model)
    qs = research.search_queries("Does teach-back improve comprehension of consent?")
    assert qs and not any("systematic review" in q for q in qs)


def test_doi_written_in_question_is_a_given_seed(fake_graph, monkeypatch):
    seen = {}
    monkeypatch.setattr(research, "seed_works", lambda q, dois, n, queries=None: seen.setdefault("dois", dois) and
                        [_w("A"), _w("B"), _w("D")])
    research.snowball("Start from Vehovar 2026, 10.1093/jssam/smag003. Can paradata flag careless answers?",
                      screen=fake_graph)
    assert "10.1093/jssam/smag003" in seen["dois"]


def test_few_relevant_seeds_triggers_one_broader_search(fake_graph, monkeypatch):
    calls = []
    monkeypatch.setattr(research, "search_queries",
                        lambda q, tried=None: calls.append(tried) or (["broad field terms"] if tried else ["narrow"]))
    batches = []
    def seeds(q, dois, n, queries=None):
        batches.append(queries)
        return [_w("D")] if queries == ["narrow"] else [_w("A"), _w("B")]
    monkeypatch.setattr(research, "seed_works", seeds)
    r = research.snowball(_TOPIC, screen=fake_graph)
    assert calls == [None, ["narrow"]] and batches == [["narrow"], ["broad field terms"]]
    assert {"A", "B"} <= {p["id"] for p in r["papers"]}


def test_openalex_limit_switches_graph_to_semantic_scholar(fake_graph, monkeypatch):
    real = research.fetch_works
    calls = []
    def works(ids=(), dois=()):
        calls.append(research._graph["source"])
        if research._graph["source"] == "openalex" and ids:
            raise research._discover.RateLimited("https://api.openalex.org/works", 3600)
        return [_w(i) for i in ids if i in _GRAPH]
    monkeypatch.setattr(research, "fetch_works", works)
    monkeypatch.setattr(research, "_s2_rekey", lambda papers: None)
    r = research.snowball(_TOPIC, screen=fake_graph)
    assert r["graph_source"] == "s2" and r["stopped"] == "exhausted"
    assert {"C", "E", "F"} <= {p["id"] for p in r["papers"]}      # the search went on
    assert "Semantic Scholar" in r["summary"] and "s2" in calls


def test_both_limits_stop_as_rate_limited(fake_graph, monkeypatch):
    def works(ids=(), dois=()):
        if ids:
            raise research._discover.RateLimited("https://x.org/a", 600)
        return []
    monkeypatch.setattr(research, "fetch_works", works)
    monkeypatch.setattr(research, "_s2_rekey", lambda papers: None)
    r = research.snowball(_TOPIC, screen=fake_graph)
    assert r["stopped"] == "rate_limited" and "both OpenAlex" in r["summary"]


def test_s2_work_maps_fields_and_refs():
    w = research._s2_work({"paperId": "abc", "externalIds": {"DOI": "10.1/X"}, "title": "T",
                           "year": 2020, "citationCount": 5, "publicationTypes": ["Review"],
                           "isOpenAccess": True, "abstract": "A", "references": [{"paperId": "r1"}, {}]})
    assert (w["id"], w["doi"], w["type"], w["refs"]) == ("S2:abc", "10.1/x", "review", ["S2:r1"])


def test_keys_file_is_shared_and_env_wins(tmp_path, monkeypatch):
    from worth_your_read import config
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    config._keys_cache.update(mtime=None, data={})
    for env in ("WYR_S2_API_KEY", "S2_API_KEY", "WYR_OPENALEX_API_KEY", "WYR_CONTACT_EMAIL"):
        monkeypatch.delenv(env, raising=False)
    assert config.S2_API_KEY == "" and config.USER_AGENT == "WorthYourRead/0.1"
    path = config.save_keys({"S2_API_KEY": " s2key ", "CONTACT_EMAIL": "me@lab.org", "BOGUS": "x"})
    import os, stat
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert config.S2_API_KEY == "s2key" and "me@lab.org" in config.USER_AGENT
    assert "BOGUS" not in config.saved_keys()
    monkeypatch.setenv("WYR_S2_API_KEY", "fromenv")
    assert config.S2_API_KEY == "fromenv"
    config.save_keys({"CONTACT_EMAIL": ""})               # empty removes
    assert "CONTACT_EMAIL" not in config.saved_keys()


def test_openalex_goes_on_without_a_refused_key(monkeypatch):
    """A saved key OpenAlex refuses (not activated yet) must not break search."""
    from worth_your_read import config, discover
    monkeypatch.setenv("WYR_OPENALEX_API_KEY", "pending-key")
    monkeypatch.setattr(discover, "_refused_key", ["", 0.0])
    sent = []

    class R:
        def __init__(self, code):
            self.status_code = code
        def json(self):
            return {"code": "key_not_activated"} if self.status_code == 403 else {"results": [1]}
        def raise_for_status(self):
            pass

    def get(url, params, **kw):
        sent.append("api_key" in params)
        return R(403 if "api_key" in params else 200)

    monkeypatch.setattr(discover.requests, "get", get)
    assert discover._get_json(discover.OPENALEX, {"search": "x"}) == {"results": [1]}
    assert sent == [True, False]
    discover._get_json(discover.OPENALEX, {"search": "y"})     # refused key not resent
    assert sent == [True, False, False]


def test_deep_search_answers_from_its_top_papers(monkeypatch):
    import asyncio
    from worth_your_read import server
    fake = {"papers": [
        {"doi": "10.1/paywalled", "title": "A", "relevance": 3, "is_oa": False, "cited_by": 900},
        {"doi": "10.1/support", "title": "B", "relevance": 2, "is_oa": True, "cited_by": 5000},
        {"doi": "10.1/open", "title": "C", "relevance": 3, "is_oa": True, "cited_by": 10},
        {"doi": "10.1/given", "title": "D", "relevance": None, "is_oa": False}],
        "rounds": [{}, {}], "stopped": "exhausted", "seen": 9, "summary": "4 relevant papers."}
    monkeypatch.setattr(server._research, "snowball", lambda q, **kw: fake)
    asked = {}
    def ask(q, refs, n):
        asked.update(refs=refs, n=n)
        return {"summary": "**q?**\n\nShort answer.", "card": "ANSWER CARD", "overview": [],
                "claims": [], "grounded": 1, "ungrounded": 0}
    monkeypatch.setattr(server, "ask_across", ask)
    out = asyncio.run(server.deep_search("q?"))
    # direct hits and given papers first, open access before paywalled, then supporting
    assert asked["refs"] == ["10.1/open", "10.1/paywalled", "10.1/given", "10.1/support"]
    assert out["summary"].startswith("**q?**") and "4 relevant papers." in out["summary"]
    assert out["card"].startswith("ANSWER CARD") and "Directly on the question" in out["card"]
    assert out["answer"]["grounded"] == 1
