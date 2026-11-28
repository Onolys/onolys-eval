#!/usr/bin/env python3
"""Validate the explicit eval release target bundle and create the local Hosting target mapping.

Eval always runs isolated (EVAL_GCP_PROJECT required). No cloud commands or credentials are used here.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys


def validate(env: dict[str, str]) -> None:
    project = env.get('EVAL_GCP_PROJECT', '')
    if project != 'onolys-eval':
        raise ValueError('EVAL_GCP_PROJECT must be onolys-eval')
    values = {field: env.get(f'EVAL_{field}', '') for field in ('WIF_PROVIDER', 'DEPLOYER_SA', 'HOSTING_SITE')}
    missing = [f'EVAL_{field}' for field, value in values.items() if not value]
    if missing:
        raise ValueError('Active isolated target requires ' + ', '.join(missing))
    if not re.fullmatch(r'projects/[0-9]+/locations/global/workloadIdentityPools/[a-z0-9-]+/providers/[a-z0-9-]+', values['WIF_PROVIDER']):
        raise ValueError('EVAL_WIF_PROVIDER must be a full workload identity provider resource name')
    if not re.fullmatch(r'[a-z][a-z0-9-]*@' + re.escape(project) + r'\.iam\.gserviceaccount\.com', values['DEPLOYER_SA']):
        raise ValueError(f'EVAL_DEPLOYER_SA must belong to {project}')
    # Eval signs in through its own project's Firebase web app.
    for field in ('API_KEY', 'AUTH_DOMAIN', 'APP_ID'):
        value = env.get(f'EVAL_VITE_FIREBASE_{field}', '')
        if not value or any(char.isspace() for char in value):
            raise ValueError(f'EVAL_VITE_FIREBASE_{field} is required for eval')
    if env['EVAL_VITE_FIREBASE_AUTH_DOMAIN'] != 'onolys-eval.firebaseapp.com':
        raise ValueError('Eval must use its own Firebase auth domain')
    if not re.fullmatch(r'1:[0-9]+:web:[a-z0-9]+', env['EVAL_VITE_FIREBASE_APP_ID']):
        raise ValueError('Eval needs its own Firebase web app ID')
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{2,28}[a-z0-9]', values['HOSTING_SITE']):
        raise ValueError('EVAL_HOSTING_SITE must name a new isolated Firebase Hosting site')


def configure_hosting(config: Path, project: str, target: str, site: str) -> None:
    """Map only the requested target in this job's checkout; retain checked-in mappings."""
    data = json.loads(config.read_text())
    hosting = data.get('hosting', [])
    hosting = [hosting] if isinstance(hosting, dict) else hosting
    if not any(entry.get('target') == target for entry in hosting):
        raise ValueError(f'{config} has no Hosting target {target}')
    rc = config.parent / '.firebaserc'
    mapping = json.loads(rc.read_text()) if rc.exists() else {}
    mapping.setdefault('targets', {}).setdefault(project, {}).setdefault('hosting', {})[target] = [site]
    rc.write_text(json.dumps(mapping, indent=2) + '\n')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('eval')
    hosting = sub.add_parser('hosting')
    hosting.add_argument('config', type=Path)
    hosting.add_argument('project')
    hosting.add_argument('target')
    hosting.add_argument('site')
    args = parser.parse_args()
    try:
        if args.command == 'hosting':
            configure_hosting(args.config, args.project, args.target, args.site)
        else:
            validate(dict(os.environ))
    except (ValueError, OSError) as exc:
        print(f'Invalid release target: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
