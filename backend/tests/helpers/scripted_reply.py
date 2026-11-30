"""Script LLM replies while letting the pinned engine produce and validate its report."""

import asyncio
import json
from types import SimpleNamespace

from onolys_engine import FixtureClient, LLMBadOutput, LLMError, LLMUnavailable, fixture_reply


def decision_reply(request, report=None):
    """Classify marked quotes and globals from the scenario's scripted scores."""
    report = report or {}
    codes = {entry["quote"]: item["item_id"]
             for item in report.get("behaviours", []) for entry in item["instances"]}
    scores = {item["item_id"]: str(item["onolys"]["score"]) for item in report.get("globals", [])}
    answers = {}
    for question in request.questions:
        if question.name == "code":
            part = request.input.partition("[[")[2].partition("]]")[0]
            choice = codes.get(part, "none")
            alternative = "question" if choice == "none" else "none"
        else:
            choice = scores.get(question.name, "3")
            alternative = "2" if choice == "1" else "1"
        answers[question.name] = {"choice": choice, "probabilities": {choice: 0.8, alternative: 0.2}}
    return answers


def reply(request, evaluation, report=None):
    name = request.response_model.__name__
    user = json.loads(next(message.content for message in request.messages if message.role == "user"))
    if name == "PartResponse":
        codes = {entry["quote"]: item["item_id"]
                 for item in (report or {}).get("behaviours", []) for entry in item["instances"]}
        return {"parts": [{"id": part["id"], "code": codes.get(part["text"])}
                          for turn in user["turns"] for part in turn.get("parts", [])
                          if "id" in part]}

    # The parts evaluation shares the MITI globals and tips and has no recorded fixture.
    fixture_evaluation = "miti" if evaluation == "miti-parts" else evaluation
    base = fixture_reply(request, fixture_evaluation) if name != "OneshotResponse" else {"tips": []}
    if report is None and name != "OneshotResponse":
        return base

    by_turn = {}
    labels = {}
    for item in (report or {}).get("behaviours", []):
        for instance in item["instances"]:
            code = item["item_id"]
            entry = {"quote": instance["quote"], "code": code, "rationale": instance["rationale"]}
            by_turn.setdefault(instance["turn_id"], []).append((instance["start"], entry))
            labels[instance["quote"]] = code
    if name in {"CodeResponse", "OneshotResponse"}:
        volleys = {}
        for turn in user["turns"]:
            if "volley_id" in turn:
                utterances = volleys.setdefault(turn["volley_id"], [])
                if "turn_id" in turn:
                    proposals = by_turn.get(turn["turn_id"], [])
                else:
                    proposals = next((items for items in by_turn.values()
                                      if all(entry["quote"] in turn["text"] for _, entry in items)), [])
                utterances.extend(entry for _, entry in sorted(proposals, key=lambda pair: pair[0]))
        base["volleys"] = [{"volley_id": volley, "utterances": items}
                           for volley, items in volleys.items()]
    if name in {"GlobalsResponse", "OneshotResponse"}:
        base["globals"] = {
            key: {"score": 3, "reason": "Synthetic limited evidence.",
                  "evidence": [], "poor_practice_cited": []}
            for key in ("cct", "sst", "partnership", "empathy")
        }
        for item in (report or {}).get("globals", []):
            rating = item["onolys"]
            base["globals"][item["item_id"]] = {
                "score": rating["score"], "reason": rating["reason"], "poor_practice_cited": [],
                "evidence": [{"turn_id": e["turn_id"], "quote": e["quote"]}
                             for e in rating.get("evidence", [])],
            }
    if name == "ReflectionsResponse":
        for item, answer in zip(user["items"], base["items"], strict=True):
            answer["label"] = labels[item["reflection"]]
    return base


class ScriptedFixture(FixtureClient):
    """Replay the cell's script and add its synthetic token totals to one LLM call."""

    def __init__(self, evaluation, *, report=None, usage=None, error=None, stopped=None):
        self.usage, self.stopped = usage or {}, stopped

        def scripted(request):
            if error:
                error_type = (LLMUnavailable if error in {"provider_error", "provider_unavailable"}
                              else LLMBadOutput)
                raise error_type("Synthetic provider failure")
            if evaluation == "miti-jev":
                return decision_reply(request, report)
            return reply(request, evaluation, report)

        super().__init__(replies=scripted)

    async def send(self, req, metrics=None):
        if self.stopped is not None:
            self.stopped.set()
            await asyncio.Future()
        first_call = not self.received
        try:
            result = await super().send(req)
        except LLMError:
            if metrics is not None:
                usage = SimpleNamespace(input_tokens=0, output_tokens=0, cache_read_tokens=0,
                                        cache_write_tokens=0, cost_usd=None)
                self._set_usage(usage, first_call)
                metrics.record(req, "fixture", usage, 0.0, 1, False)
            raise
        self._set_usage(result.usage, first_call)
        if metrics is not None:
            metrics.record(req, result.model, result.usage, 0.0, 1, True)
        return result

    async def decide(self, req, metrics=None):
        first_call = not self.received
        result = await super().decide(req)
        self._set_usage(result.usage, first_call)
        if metrics is not None:
            metrics.record(req, result.model, result.usage, result.latency_ms, result.attempts, True)
        return result

    def _set_usage(self, usage, first_call):
        if first_call:
            for field in ("input_tokens", "output_tokens", "cost_usd"):
                if field in self.usage:
                    setattr(usage, field, self.usage[field])
        elif "cost_usd" in self.usage:
            usage.cost_usd = 0.0
