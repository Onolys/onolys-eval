"""The release preflight validates the exact set of deploy variables."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("release_target.py")


@pytest.fixture
def release_env():
    return {
        "GCP_PROJECT": "onolys-eval",
        "WIF_PROVIDER": "projects/123/locations/global/workloadIdentityPools/github/providers/github",
        "DEPLOYER_SA": "deploy@onolys-eval.iam.gserviceaccount.com",
        "HOSTING_SITE": "onolys-eval-app",
        "VITE_FIREBASE_API_KEY": "fake-public-api-key",
        "VITE_FIREBASE_AUTH_DOMAIN": "onolys-eval.firebaseapp.com",
        "VITE_FIREBASE_APP_ID": "1:123:web:abc",
    }


def test_cli_accepts_deploy_variables(release_env):
    result = subprocess.run(
        [sys.executable, SCRIPT, "eval"], check=False, env=release_env, capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name",
    (
        "GCP_PROJECT",
        "WIF_PROVIDER",
        "DEPLOYER_SA",
        "HOSTING_SITE",
        "VITE_FIREBASE_API_KEY",
        "VITE_FIREBASE_AUTH_DOMAIN",
        "VITE_FIREBASE_APP_ID",
    ),
)
def test_cli_names_each_missing_deploy_variable(name, release_env):
    del release_env[name]

    result = subprocess.run(
        [sys.executable, SCRIPT, "eval"], check=False, env=release_env, capture_output=True, text=True,
    )

    assert result.returncode == 1
    assert f" {name} " in f"{result.stderr.strip()} "
