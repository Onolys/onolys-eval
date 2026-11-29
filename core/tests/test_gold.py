"""Gold file contract: strict and partial labels, summaries, schema."""
import json
from importlib.resources import files

import pytest
from helpers.contract_data import gold_data
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS, Gold, compute_summaries, load_gold


def test_gold_summary_only_loads_and_schema_is_current(tmp_path):
    data = gold_data()
    path = tmp_path / "reference.json"
    path.write_text(json.dumps(data))
    gold = load_gold(path)
    assert gold.utterance_codes is None
    assert gold.summaries.pct_cr == .75
    assert gold.summaries.reflection_question_ratio == 2
    schema = json.loads(files("onolys_eval").joinpath("schemas/gold.v1.schema.json").read_text())
    assert schema == Gold.model_json_schema(by_alias=True)
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(data)


@pytest.mark.parametrize("target,key,value", [
    ("counts", "bad", 1), ("counts", "gi", -1), ("counts", "gi", True),
    ("globals", "cct", 6), ("globals", "cct", 0), ("globals", "cct", 1.5),
    ("globals", "unknown", 3), ("parse", "unknown", "x"),
])
def test_gold_rejects_bad_scores_and_unknown_keys(target, key, value):
    data = gold_data()
    data[target][key] = value
    with pytest.raises(ValidationError):
        Gold.model_validate(data)
    schema = Gold.model_json_schema(by_alias=True)
    assert list(Draft202012Validator(schema).iter_errors(data))


def test_gold_counts_are_partial_but_summaries_stay_computed():
    data = gold_data()
    del data["counts"]["gi"]  # no longer required: unlabeled, not zero
    Gold.model_validate(data)
    data = gold_data()
    data["summaries"]["pct_cr"] = .9
    with pytest.raises(ValidationError, match="summaries"):
        Gold.model_validate(data)


def test_gold_accepts_optional_utterance_codes_and_zero_denominators():
    data = gold_data()
    data["utterance_codes"] = [{"turn_id": "t1", "codes": ["question"], "note": "test"}]
    assert Gold.model_validate(data).utterance_codes[0].codes == ["question"]
    data["utterance_codes"][0]["codes"] = ["not-a-code"]
    with pytest.raises(ValidationError):
        Gold.model_validate(data)
    assert compute_summaries(dict.fromkeys(COUNT_IDS, 0), data["globals"])["pct_cr"] is None


def test_gold_ids_follow_engine_pack():
    from onolys_engine import Engine
    pack = Engine.load("miti").protocol().data
    assert set(COUNT_IDS) == {i["id"] for i in pack["items"] if i["kind"] == "count"}
    assert set(GLOBAL_IDS) == {i["id"] for i in pack["items"] if i["kind"] == "global"}
    assert set(gold_data()["summaries"]) == {i["id"] for i in pack["summaries"]}


@pytest.mark.parametrize("path", [(), ("source",), ("summaries",)])
def test_gold_rejects_unknown_keys_at_each_level(path):
    data = gold_data()
    target = data
    for key in path:
        target = target[key]
    target["unexpected"] = "value"
    with pytest.raises(ValidationError):
        Gold.model_validate(data)


def test_gold_accepts_zero_based_half_open_turn_range():
    data = gold_data()
    data["coded_span"] = {"start_turn": 0, "end_turn": 2}
    assert Gold.model_validate(data).coded_span.model_dump() == data["coded_span"]


def partial_gold(**fields):
    base = gold_data()
    data = {k: base[k] for k in ("schema", "dataset_id", "session_id", "source", "coded_span", "parse")}
    data.update(fields)
    return data


def test_partial_gold_counts_only_validates_and_schema_accepts():
    data = partial_gold(counts={"question": 4, "sr": 1, "cr": None},
                        summaries={"technical": None, "relational": None, "pct_cr": None,
                                   "reflection_question_ratio": None,
                                   "total_mia": None, "total_mina": None},
                        label_source="human AnnoMI codes mapped", label_scheme="AnnoMI")
    gold = Gold.model_validate(data)
    assert gold.globals is None and gold.counts["question"] == 4
    schema = Gold.model_json_schema(by_alias=True)
    assert not list(Draft202012Validator(schema).iter_errors(data))


def test_partial_gold_quality_only_and_empty_validate():
    assert Gold.model_validate(partial_gold(quality_label="high")).quality_label == "high"
    empty = Gold.model_validate(partial_gold())
    assert empty.counts == {} and empty.globals is None and empty.summaries is None
    assert empty.quality_label is None
    schema = Gold.model_json_schema(by_alias=True)
    for data in (partial_gold(quality_label="low"), partial_gold()):
        assert not list(Draft202012Validator(schema).iter_errors(data))
    with pytest.raises(ValidationError):
        Gold.model_validate(partial_gold(quality_label="medium"))


def test_partial_globals_individually_nullable_and_range_checked():
    gold = Gold.model_validate(partial_gold(globals={"cct": 4, "sst": None}))
    assert gold.globals == {"cct": 4, "sst": None}
    with pytest.raises(ValidationError):
        Gold.model_validate(partial_gold(globals={"cct": 6}))


def test_partial_summaries_validated_only_from_present_inputs():
    ok = partial_gold(counts={"cr": 3, "sr": 1}, summaries={"pct_cr": .75, "technical": None})
    assert Gold.model_validate(ok).summaries.pct_cr == .75
    bad = partial_gold(counts={"cr": 3, "sr": 1}, summaries={"pct_cr": .5})
    with pytest.raises(ValidationError, match="summaries"):
        Gold.model_validate(bad)
    invented = partial_gold(counts={"cr": 3}, summaries={"technical": 3.0})
    with pytest.raises(ValidationError, match="summaries"):
        Gold.model_validate(invented)


def test_full_gold_summaries_still_enforced_and_unchanged_dump():
    data = gold_data()
    gold = Gold.model_validate(data)
    assert gold.model_dump(mode="json", by_alias=True)["summaries"] == data["summaries"]
    data["summaries"]["total_mia"] = 99
    with pytest.raises(ValidationError, match="summaries"):
        Gold.model_validate(data)
