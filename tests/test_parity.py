"""The browser demo (web/engine.js) must behave exactly like the Python engine."""
import json
import os
import subprocess

from voice_agents.engine import Session, load_spec

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENARIOS = json.load(open(os.path.join(ROOT, "tests", "scenarios.json")))
EXTRA = [
    {"agent": "real_estate", "turns": ["Tom", "buy", "Austin", "hmm", "eh", "this month", "yes", "512 555 0101", "no", "the area", "Round Rock", "yes"]},
    {"agent": "home_services", "turns": ["heater broke", "right now please", "Li Wei", "9 Lake Dr", "nine seven two five five five one two one two", "no", "phone", "nine seven two five five five one two one three", "yes"]},
]

NODE = r"""
const fs = require('fs');
const E = require(process.argv[1] + '/web/engine.js');
const runs = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = runs.map(sc => {
  const spec = JSON.parse(fs.readFileSync(process.argv[1] + '/agents/' + sc.agent + '.json', 'utf8'));
  const s = new E.Session(spec);
  s.start();
  let r = null;
  for (const t of sc.turns) r = s.handle(t);
  return { transcript: s.transcript, data: r.data, raw: r.raw, outcome: r.outcome, action: r.action, state: r.state };
});
process.stdout.write(JSON.stringify(out));
"""


def python_run(sc):
    s = Session(load_spec(sc["agent"]))
    s.start()
    r = None
    for t in sc["turns"]:
        r = s.handle(t)
    return {"transcript": s.transcript, "data": r["data"], "raw": r["raw"],
            "outcome": r["outcome"], "action": r["action"], "state": r["state"]}


def test_js_engine_matches_python():
    runs = SCENARIOS + EXTRA
    proc = subprocess.run(["node", "-e", NODE, ROOT], input=json.dumps(runs),
                          capture_output=True, text=True, check=True)
    js = json.loads(proc.stdout)
    for sc, j in zip(runs, js):
        p = python_run(sc)
        assert j == p, sc.get("id", sc["turns"][0])
