# Evaluation site

Sign in with a verified, allowlisted account to compare MITI coding across
engine configurations and against available human labels. Eval accounts are
issued by the operator in the separate `onolys-eval` Firebase project.
[Open the eval site](https://onolys-eval-app.web.app)

## Launch a run

1. Open **New Run**. In **Dataset** mode, choose a dataset and use **Sessions to
   run** to take the first N sessions in manifest order. The picker shows the
   source media and available labels. [Dataset reference](eval-datasets.md)
2. In **Upload** mode, choose one audio file (`.mp3`, `.wav`, `.m4a`, `.webm` or
   `.ogg`), a `transcript.v1` JSON file or a UTF-8 `.txt` transcript. You can
   attach optional `gold.v1` human labels. Enter a change goal and language and,
   if needed, set a coded span in turns or milliseconds. In plain text, use
   `T:` for the clinician and `C:` for the client. When the upload asks you to
   identify the clinician, review the speaker samples and confirm the label.
3. Select **Engines**, **Models**, **Tiers** and **Efforts**. Each model has its
   own tiers, and each tier lists its supported efforts. Select `miti-parts`
   to assign codes to parts within clinician turns with a chat model. Select
   `miti-jev` to classify parts and rate globals with **TypeSafe Jev**.
   The form disables models that do not match the selected evaluations.
   Start separate runs for chat and classifier evaluations. The preview shows
   valid combinations, skipped combinations and planned units. The site
   gets its options and mode-specific defaults from `GET /v1/options`. The
   defaults use the configured production evaluation and resolved `mid`
   route, identified with **(prod)**. [API reference](backend-api.md)
4. Choose **1** or **3** under **Runs per cell**. A launch creates a separate
   run for each engine and valid model/tier/effort combination. Units within
   each run are the selected sessions multiplied by repeats. The whole
   launch can have up to **499 units**. Human labels come from dataset or
   uploaded gold and serve as a reference in Compare.
5. Click **Start run**. If saved queued, running or completed runs match
   the sessions and settings, **Duplicate runs** lists the matches. Open
   one of them, cancel the dialog, or choose **Run all anyway** to repeat
   the entire launch.

Cloud Tasks schedules the units, and the eval worker runs each cell through
`CellWorker` with the pinned engine. A single-run launch opens its details
page. A multi-run launch returns to History. Work continues after the browser
closes.

## Find and manage runs

**History** shows one row per saved run, with its dataset or upload, number
of sessions, evaluation, model and tier, effort and repeats, engine version,
status, failures and estimated cost. Use search, date and column filters,
or sorting to find a run.

| Action | Behavior |
|---|---|
| **Open** | Opens Compare for a finished run with completed units. For other runs it opens the details and progress page. |
| **Details** | Opens progress, usage, the saved configuration and individual unit results. |
| **Re-run** | Starts a new run with the saved sessions, model route and repeats using the currently installed engine. Changed or missing saved input or an incompatible model kind prevents the rerun. |
| **Cancel run** | Stops work that has yet to start. A claimed unit can finish, and finished results stay available. |
| **Delete** | Removes a finished run, its units, reports and output files after confirmation. Datasets, gold and saved sessions stay available. |

Select up to four finished runs with completed units and the same saved
session set, then click **Compare**. A partial or cancelled run is eligible
when it has completed units. Run details expose the saved engine version,
engine source commit and eval release commit.

## Read a comparison

The [MITI report definition](../../backend/src/onolys_eval_backend/reports/miti.yaml)
supplies **Overview**, **Deep dive** and **More analysis**. The comparison header
identifies selected runs, and the run chips control which results are included.

- **Overview** shows the leaderboard, verdict and metric heatmap.
- **Deep dive** shows global ratings, line and slot agreement, confusion and rationales.
- **More analysis** shows cost against count error, reliability, error by interview and session length, and the human baseline.

Human labels can cover only some codes or globals. Missing labels and
unavailable engine outputs show as missing where applicable. For metrics that
require paired values, only successful results with both values are included.
Use the reported sample counts when comparing scores across cohorts.

### Global view

Choose **All sessions** for a searchable score matrix, or select one session to
see its scores and evidence. The **Globals** chips filter Cultivating Change Talk,
Softening Sustain Talk, Partnership and Empathy. Expand a session's details to
see saved reasons, evidence quotes and any tips, grouped by run and repeat.
Unavailable ratings or reasons have an accompanying status when one was saved.
`miti-jev` shows global scores and saves empty reasons and tips.

### Line view

Open **Agreement by session** to see aligned human-line counts and per-run
agreement percentages for each session and for **All**. A cell can show **n/a**
with a reason, such as missing line output. Select a row to open its transcript
evidence below. Use the filters to focus on particular codes or disagreements,
and select a turn to inspect the human code and saved engine evidence where
available.

For `miti-parts` and `miti-jev`, line agreement uses the combined codes from
all parts of each clinician turn. Slot agreement uses the same fixed
transcript volleys as `miti`. The turn popup shows each saved part as a quote.
The saved `miti-jev` unit output includes each part's and global's classifier
probabilities.

### Engine changes and cost

When the selected runs use different engine versions, the comparison header
shows **Engine differs**. Choose **Show changes** to read the installed
engine's versioned Engine and Protocol notes between the compared versions.

Token totals are input plus output tokens. Cost marked `~$` is an estimate
based on provider-reported cost when available, otherwise on bundled model
prices. Unknown prices remain unpriced. Speech transcription is excluded.
Queue concurrency limits simultaneous work and there is no total spend cap.
