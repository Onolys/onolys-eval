"""Evaluation identities shared by the CLI, metrics and report parser."""

DEFAULT_EVALUATION = "miti"
LINE_TABLE_EVALUATION = DEFAULT_EVALUATION
EVALUATION_IDS = (DEFAULT_EVALUATION, "oneshot-single", "oneshot-split", "miti-parts", "miti-jev")
LINE_EVALUATIONS = (DEFAULT_EVALUATION, "miti-parts", "miti-jev")
EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")
