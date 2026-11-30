"""Exercise the Cloud Run service lookup with offline responses."""
import importlib.util
import json
import pathlib
import urllib.error


spec = importlib.util.spec_from_file_location("live_tfvars", pathlib.Path(__file__).with_name("live-tfvars.py"))
live_tfvars = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live_tfvars)


def test_writes_only_the_deployed_sha(tmp_path, monkeypatch):
    service = json.loads('''{
      "name": "projects/onolys-eval/locations/us-central1/services/onolys-eval-backend-eval",
      "template": {"containers": [{"env": [
        {"name": "ENV", "value": "staging"},
        {"name": "GIT_SHA", "value": "abc123"},
        {"name": "LLM_MODEL", "value": "fixture-model"},
        {"name": "ALLOWED_EMAILS", "valueSource": {"secretKeyRef": {"secret": "fixture-secret", "version": "latest"}}}
      ]}]}
    }''')
    output = tmp_path / "live.tfvars"

    def fetch_service(region):
        assert region == "us-central1"
        return service

    monkeypatch.setattr(live_tfvars, "OUTPUT", output)
    monkeypatch.setattr(live_tfvars, "fetch_service", fetch_service)

    assert live_tfvars.main([]) == 0
    assert output.read_text().splitlines()[1:] == ['git_sha = "abc123"']


def test_missing_service_fails_without_replacing_output(tmp_path, monkeypatch, capsys):
    output = tmp_path / "live.tfvars"
    output.write_text('git_sha = "old-sha"\n')

    def missing_service(region):
        assert region == "europe-west1"
        raise urllib.error.HTTPError("https://run.googleapis.com", 404, "Not Found", {}, None)

    monkeypatch.setattr(live_tfvars, "OUTPUT", output)
    monkeypatch.setattr(live_tfvars, "fetch_service", missing_service)

    assert live_tfvars.main(["--region", "europe-west1"]) == 1
    assert "onolys-eval-backend-eval not found" in capsys.readouterr().err
    assert output.read_text() == 'git_sha = "old-sha"\n'
