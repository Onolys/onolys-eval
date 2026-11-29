"""Native compare scenarios (`fixtures/compare/<name>.json`) in the shapes the pure metric code takes.

The scenario is an engine x combo grid: each recorded cell lists the engines that recorded it. The
compare code works per engine and combo, so each (cell, engine) pair becomes one view cell whose
`combo_key` is `<engine>|<model>/<tier>/<effort>`, as the backend serves it.
"""
from compare.data import load_scenario


def combo_key(combo):
    return f"{combo['model']}/{combo['tier']}/{combo['effort']}"


def view(name):
    """(eval run, view cells, prices) of one scenario."""
    scn = load_scenario(name)
    cells = []
    for c in scn["cells"]:
        usage = c["usage"]
        for engine in c["engines"]:
            cells.append({
                "sid": c["session"], "engine": engine, "combo_key": f"{engine}|{c['combo']}",
                "repeat": c["repeat"], "attempt": c["attempt"], "status": c["status"],
                "started": c["started"], "ended": c["ended"],
                "error": {"code": c["error"]} if c["error"] else None,
                "run_info": {"usage": usage} if usage is not None else None})
    combos = [{"combo_key": f"{e}|{combo_key(c)}", "litellm_id": c["litellm_id"]}
              for e in scn["engines"] for c in scn["combos"]]
    eval_run = {"status": scn["status"], "cancelled_at": scn["cancelled_at"], "combos": combos}
    return eval_run, cells, scn["prices"]
