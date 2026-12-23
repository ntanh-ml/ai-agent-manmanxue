"""python -m unittest discover -s tests（不需要 Ollama，也不會跑測試集的評分）"""
import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import agent  # noqa: E402
import evaluate  # noqa: E402
import rules  # noqa: E402
from sorter_faults import CLASSES, DEV_COUNTS, FAULTS, TEST_COUNTS, Scenario, dev_set, make_set, simulate, test_set, unforeseen_set  # noqa: E402
from tools import VALID_STEPS, CaseTools, load_handbook  # noqa: E402


class Sim(unittest.TestCase):
    def test_same_seed_same_data(self):
        sc = dev_set()[3]
        self.assertEqual(simulate(sc), simulate(sc))

    def test_counts_and_no_overlap(self):
        d, s = dev_set(), test_set()
        self.assertEqual((len(d), len(s)), (sum(DEV_COUNTS.values()), 96))
        self.assertFalse({x.seed for x in d} & {x.seed for x in s})
        self.assertEqual({x.label for x in s}, set(CLASSES))

    def test_healthy_line_balances(self):
        for seed in range(30):
            r = simulate(Scenario("x", seed, "normal", "steady"))["rows"]
            inc = lambda k: r[-1][k] - r[0][k]
            self.assertEqual(inc("end_count"), inc("count_reject"))
            self.assertLessEqual(abs(inc("gate_count") - inc("count_a") - inc("count_b") - inc("end_count")), 6)

    def test_case_id_is_neutral(self):
        for sc in dev_set() + test_set() + unforeseen_set():
            self.assertRegex(sc.sid, r"^[DSU]\d{3}$")

    def test_unforeseen_faults_really_happen(self):
        """每個 U 案例的資料都要和同一個 seed、沒有故障的版本不同。"""
        for sc in unforeseen_set():
            ok = Scenario(sc.sid, sc.seed, "normal", "", sc.duration, sc.speed, events=sc.events)
            self.assertNotEqual(simulate(sc)["rows"], simulate(ok)["rows"], sc.kind)


class ReadOnly(unittest.TestCase):
    def test_tools_never_change_data(self):
        d = simulate(dev_set()[0])
        before = repr(d)
        t = CaseTools(d)
        t.list_signals(), t.overview(), t.read_alarms(), t.search_handbook("打滑"), t.read_signal("gate_count"), t.read_signal("nope"), t.read_signal("cam_gray", 50, 40)
        self.assertEqual(before, repr(d))

    def test_agent_has_only_read_tools(self):
        names = {t["function"]["name"] for t in agent.TOOLS}
        self.assertEqual(names, {"list_signals", "overview", "read_signal", "read_alarms", "search_handbook", "submit_diagnosis"})

    def test_no_label_leak(self):
        for sc in dev_set():
            t = CaseTools(simulate(sc))
            text = repr(t.list_signals()) + repr(t.overview()) + repr(t.read_alarms()) + repr(t.read_signal("end_count"))
            for w in FAULTS + ("stuck_on", "stuck_off", "few_lost", "starve", ":short", ":hidden", "severity", "label"):
                self.assertNotIn(w, text)

    def test_no_network_or_write_in_tools(self):
        tree = ast.parse(open(os.path.join(ROOT, "tools.py"), encoding="utf-8").read())
        mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        self.assertEqual(mods, {"os", "re"})


class Handbook(unittest.TestCase):
    def test_every_fault_and_step_is_in_handbook(self):
        text = "\n".join(s["title"] + s["body"] for s in load_handbook())
        for f in FAULTS:
            self.assertIn(f, text)
        for steps in VALID_STEPS.values():
            for s in steps:
                self.assertIn(s + " ", text)

    def test_unknown_fault_is_not_described(self):
        text = "\n".join(s["body"] for s in load_handbook())
        self.assertNotIn("聯軸器", text)


def fake(script):
    it = iter(script)

    def chat(msgs, timeout=0, **kw):
        n = next(it)
        return n if isinstance(n, dict) else {"role": "assistant", "content": n}
    return chat


def call(tool, /, **a):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": tool, "arguments": a}}]}


class Loop(unittest.TestCase):
    data = simulate(dev_set()[0])

    def test_normal_flow_and_evidence_check(self):
        first = CaseTools(self.data).read_signal("gate_count")["buckets"][0]["first"]
        a = agent.diagnose(self.data, fake([call("list_signals"), call("read_signal", name="gate_count"), call(
            "submit_diagnosis", cause="normal", evidence=[{"signal": "gate_count", "value": first, "meaning": ""}, {"signal": "gate_count", "value": 99999, "meaning": ""}], next_step="N1 維持觀察", explanation="")] * 2))
        self.assertEqual((a["cause"], a["next_step"]), ("normal", "N1"))
        self.assertIn("99999", a["sent_back"]["why"])
        self.assertEqual(evaluate.cited_ok(a, a["seen"]), (1, 2))

    def test_bad_calls_do_not_crash(self):
        a = agent.diagnose(self.data, fake([call("nope"), call("read_signal", wrong=1), call("read_signal", name="gate_count", buckets="x"), "只有文字"] + [call("submit_diagnosis", cause="other", evidence=[], next_step="N3", explanation="")] * 2))
        self.assertEqual(a["cause"], "other")

    def test_fault_needs_handbook_first(self):
        sub = call("submit_diagnosis", cause="belt_slip", evidence=[], next_step="B1", explanation="")
        a = agent.diagnose(self.data, fake([sub, call("search_handbook", query="belt_slip"), sub]))
        self.assertIn("belt_slip", a["sent_back"]["why"])
        self.assertIsNone(agent.diagnose(self.data, fake([call("search_handbook", query="belt_slip"), sub]))["sent_back"])

    def test_other_and_wrong_step_are_sent_back(self):
        o = call("submit_diagnosis", cause="other", evidence=[], next_step="N3", explanation="")
        self.assertIn("other", agent.diagnose(self.data, fake([o, o]))["sent_back"]["why"])
        w = call("submit_diagnosis", cause="normal", evidence=[], next_step="B3", explanation="")
        a = agent.diagnose(self.data, fake([w, w]))
        self.assertIn("B3", a["sent_back"]["why"])
        self.assertEqual(a["cause"], "normal")

    def test_every_fault_section_can_be_found_by_name(self):
        for f in FAULTS:
            t = CaseTools(self.data)
            t.search_handbook(f)
            self.assertIn(f, t.sections)

    def test_never_answers(self):
        self.assertEqual(agent.diagnose(self.data, fake(["a"] * 9))["error"], "no_tool_call")
        self.assertEqual(agent.diagnose(self.data, fake([call("list_signals")] * 40))["error"], "too_many_calls")


class Score(unittest.TestCase):
    def test_stats(self):
        self.assertEqual(evaluate.wilson(50, 100), [0.404, 0.596])
        self.assertEqual(evaluate.mcnemar([True] * 8 + [False], [False] * 8 + [True])["p"], 0.0391)

    def test_rules_run_on_fresh_cases(self):
        for sc in make_set("X", {k: 1 for k in CLASSES}, 7):
            self.assertIn(rules.diagnose(simulate(sc))["cause"], CLASSES)


if __name__ == "__main__":
    unittest.main()
