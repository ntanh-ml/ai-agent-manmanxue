"""python -m unittest discover -s v2/tests（不需要 Ollama；不會產生測試集）"""
import hashlib
import json
import os
import re
import sys
import unittest
from pathlib import Path

V2 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, V2)
import cases  # noqa: E402
import check_scorer  # noqa: E402
import explain  # noqa: E402
import facts  # noqa: E402
import run  # noqa: E402
import score  # noqa: E402
import template  # noqa: E402
from sorter_faults import dev_set, simulate, test_set, unforeseen_set  # noqa: E402
from tools import VALID_STEPS  # noqa: E402

DEV = cases.make("dev")
PACKS = [facts.build(simulate(c["sc"]), c["note"]) for c in DEV]


class OldFiles(unittest.TestCase):
    def test_version_1_is_unchanged(self):
        old = json.load(open(os.path.join(facts.ROOT, "results", "LOCK.json"), encoding="utf-8"))["files"]
        for f, h in old.items():
            self.assertEqual(hashlib.sha256(open(os.path.join(facts.ROOT, f), "rb").read().replace(b"\r\n", b"\n")).hexdigest()[:16], h, f)


class Cases(unittest.TestCase):
    def test_new_seeds_and_counts(self):
        old = {s.seed for s in dev_set() + test_set() + unforeseen_set()}
        self.assertEqual(len(old), 38 + 96 + 30)
        self.assertEqual(len({c["sc"].seed for c in DEV} - old), 18)
        self.assertFalse({c["sc"].seed for c in cases.make("calib")} & (old | {c["sc"].seed for c in DEV}))
        self.assertEqual(sum(cases.BASE["test"][0].values()) + sum(cases.BASE["test"][1].values()), 54)

    def test_note_banks_do_not_share_a_sentence(self):
        a, b = ({x[1] for v in cases.NOTES[w].values() for x in v} for w in ("dev", "test"))
        self.assertFalse(a & b)

    def test_test_set_needs_lock(self):
        if not os.path.exists(run.LOCK):
            with self.assertRaises(SystemExit):
                run.run("plus", "test")


class Pack(unittest.TestCase):
    def test_no_label_leak(self):
        for c, p in zip(DEV, PACKS):
            self.assertNotRegex(json.dumps(p), r"stuck_o|severity|fault_at|note_code|\"label\"|:short|:hidden|\"U[123]")
            self.assertEqual(p["operator_note"], c["note"])

    def test_steps_follow_handbook(self):
        for k in facts.CAUSE_ZH:
            self.assertEqual({c for c, _ in facts.steps_of(k)}, VALID_STEPS[k])

    def test_pack_is_all_the_model_gets(self):
        for p in PACKS:
            self.assertEqual(json.loads(explain.prompt(p)), p)


class Template(unittest.TestCase):
    def test_k1_to_k4_always_pass(self):
        for p in PACKS + check_scorer.packs(4242):
            for plus in (False, True):
                r = score.score(p, template.explain(p, plus), "none")
                self.assertTrue(r["clean"] and r["K4"], (p["cause"], r["errors"]))
                if plus:
                    self.assertTrue(r["K5"], p["cause"])


class Scorer(unittest.TestCase):
    def test_catches_wrong_and_accepts_right(self):
        r = check_scorer.main(777)
        k, n = map(int, r["抓到合計"].split("/"))
        self.assertGreaterEqual(k / n, 0.99)
        for v in r["冤枉"].values():
            self.assertTrue(v.startswith("0/"), r["冤枉"])

    def test_no_output_fails_everything(self):
        for bad in (None, {}, {"finding": "x"}, []):
            self.assertFalse(any(score.score(PACKS[0], bad, "none")[k] for k in run.KEYS))

    def test_scorer_uses_no_model(self):
        for f in ("score.py", "facts.py", "template.py", "cases.py"):
            self.assertIsNone(re.search(r"urllib|requests|socket|11434|11500", Path(V2, f).read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
