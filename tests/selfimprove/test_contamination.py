# ruff: noqa: E501
import time

from openjarvis.selfimprove.contamination import has_final_answer_leak, ngram_hits

ITEM = "A block of mass 2 kg slides down a rough incline of angle 30 degrees with friction 0.2 find the acceleration"


def test_verbatim_hits():
    added = "Remember: a block of mass 2 kg slides down a rough incline of angle 30 degrees, always draw forces."
    assert ngram_hits(added, [ITEM])


def test_paraphrase_clean():
    assert (
        ngram_hits("Resolve forces along and perpendicular to the slope first.", [ITEM])
        == []
    )


def test_numbers_matter():
    other = ITEM.replace("2 kg", "5 kg")
    added = "a block of mass 5 kg slides down a rough incline of angle 30 degrees"
    assert ngram_hits(added, [other])
    assert not any("5 kg" in h for h in ngram_hits(added, [ITEM]))
    assert any("5 kg" in h for h in ngram_hits(added, [other]))


def test_hindi():
    item = "एक ब्लॉक का द्रव्यमान दो किलोग्राम है और वह चिकने नत्तल पर फिसलता है तो त्वरण ज्ञात कीजिए"
    assert ngram_hits("नोट: " + item + " यह उदाहरण है", [item])
    assert ngram_hits("त्वरण निकालने के लिए बल का योग देखें", [item]) == []


def test_empty():
    assert ngram_hits("", [ITEM]) == []
    assert ngram_hits("anything here", []) == []
    assert ngram_hits("x", [""]) == []
    assert not has_final_answer_leak("", ["5"]) and not has_final_answer_leak("x", [])


def test_huge_input_fast_and_capped():
    big = " ".join(f"w{i}" for i in range(300_000))
    evals = [" ".join(f"w{i}" for i in range(0, 5000))]
    t = time.time()
    hits = ngram_hits(big, evals)
    assert time.time() - t < 5
    assert 0 < len(hits) <= 10


def test_short_eval_item_whole_match():
    assert ngram_hits("see: Find the pH of 0.1 M HCl. ok", ["find the pH of 0.1 M HCl"])


def test_final_answer_leak():
    assert has_final_answer_leak(
        "What is the acceleration? It is 3.27 m/s^2", ["3.27 m/s^2"]
    )
    assert has_final_answer_leak("Find x. Answer: 42", ["42"])
    assert not has_final_answer_leak("Use g = 9.8 m/s^2 for weight", ["3.27"])
    assert not has_final_answer_leak("The pH is 42 in this made-up case", ["42"])
