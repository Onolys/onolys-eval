"""Converting real PDFs through the CLI: warning exit codes and metadata overrides."""
import json
from pathlib import Path

import pytest
from helpers.contract_data import manifest_data
from helpers.pdf_pages import write_pdf

from onolys_eval import convert
from onolys_eval.cli import main
from onolys_eval.convert import pdf
from onolys_eval.gold import Gold
from onolys_eval.manifest import DatasetManifest


def test_real_pdf_io_and_cli_warning_exit_flags(tmp_path, monkeypatch, capsys):
    import yaml
    manifest = DatasetManifest.model_validate(manifest_data())
    manifest_path = tmp_path / 'datasets/synthetic/manifest.yaml'
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(yaml.safe_dump(manifest_data()))
    monkeypatch.setattr(convert, "manifest_path_for", lambda _: manifest_path)
    raw = tmp_path / 'cache/synthetic/raw'
    (raw/'one').mkdir(parents=True)
    body = [(75, [(70,'Utt.'),(100,'I'),(125,'Content'),(440,'Code')]),
            (110, [(70,'1'),(100,'I'),(125,'Synthetic speech'),(440,'Unknown')]),
            (160, [(70,'CCT = 4 SST = 3 PAR = 5 EMP = 5')])]
    for name in ('coded', 'uncoded'):
        write_pdf(raw/'one'/f'{name}.pdf', body)
    (raw/'fetch.json').write_text(json.dumps({'dataset_id':'synthetic','files':{
        'one/coded.pdf':{'sha256':'a'*64,'retrieved_at':'2026-11-23T00:00:00Z'}}}))
    args = ['convert','synthetic','--cache',str(tmp_path/'cache'),'--session','one','--dump']
    assert main(args) == 1
    assert 'unknown-code' in capsys.readouterr().out
    assert main(args+['--allow-warnings']) == 0
    out = tmp_path/'cache/synthetic/one'
    assert Gold.model_validate_json((out/'gold.json').read_text()).parse.warnings
    assert json.loads((out/'transcript.json').read_text())['turns'][0]['text'] == 'Synthetic speech'
    assert len(pdf.read_pdf(raw/'one/coded.pdf', manifest.sessions[0]).rows) == 1
    with pytest.raises(SystemExit):
        main(['convert','synthetic','--cache',str(Path(__file__).parent)])


def test_cli_applies_metadata_only_override_and_never_guesses_missing_globals(tmp_path, monkeypatch):
    import yaml
    manifest_path = tmp_path/'datasets/synthetic/manifest.yaml'
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(yaml.safe_dump(manifest_data()))
    monkeypatch.setattr(convert,'manifest_path_for',lambda _: manifest_path)
    cache = tmp_path/'cache'
    raw = cache/'synthetic/raw'
    (raw/'one').mkdir(parents=True)
    body = [(75, [(70,'Utt.'),(100,'I'),(125,'Content'),(440,'Code')]),
            (110, [(70,'1'),(100,'I'),(125,'Synthetic speech'),(440,'Mystery')]),
            (160, [(70,'CCT = 4 SST = 3 PAR = 5')])]
    for name in ('coded','uncoded'):
        content = body if name == 'coded' else [(y, [(x,t) for x,t in cells if x < 440]) for y,cells in body]
        write_pdf(raw/'one'/f'{name}.pdf',content)
    (raw/'fetch.json').write_text(json.dumps({'dataset_id':'synthetic','files':{
        'one/coded.pdf':{'sha256':'a'*64,'retrieved_at':'2026-11-23T00:00:00Z'}}}))
    args = ['convert','synthetic','--cache',str(cache),'--allow-warnings']
    assert main(args) == 1
    assert not (cache/'synthetic/one/gold.json').exists()
    (manifest_path.parent/'overrides').mkdir()
    (manifest_path.parent/'overrides/one.yaml').write_text(yaml.safe_dump({
        'utterance_codes':[{'turn_id':'t1','codes':['question']}], 'globals':{'empathy':5}}))
    assert main(args[:-1]) == 0
    gold = Gold.model_validate_json((cache/'synthetic/one/gold.json').read_text())
    assert gold.parse.method == 'auto+override'
    assert gold.parse.warnings == []
    assert gold.counts['question'] == 1
