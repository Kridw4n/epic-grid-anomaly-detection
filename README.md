# EPIC Grid Watch: step-by-step demo

This is a research demonstration of the finalized EPIC autoencoder. It reads recordings from the same `EPIC_Attack_Datasets-main.zip` that you supplied. The bundled ZIP is byte-for-byte identical to the original. The model is not retrained when a recording is selected.

The bundled `EPIC_Combined_Heldout_Traffic.csv` combines 13 held-out recordings from the original ZIP in sequence: 4,375 normal rows and 2,741 attack rows from FDIA1–4 and TDA1–2. Its `recording` and `recording_row` columns identify where each row came from. The source measurements and labels are preserved, and the model calculates temporal features independently within each original recording.

The dashboard scores the selected data, then replays its results in order. Recording boundaries are joins between independent experiments, not real traffic continuity. This is not a live grid connection, and replay speed is simulated. A model alert is one flagged row, not necessarily a separate incident.

## Start the dashboard

1. Extract the new continuous-demo ZIP into a folder. If an older dashboard is running, stop it with Ctrl+C in its terminal, then start this version.
2. Double-click `Start_Dashboard.bat`. Leave the terminal open. If Python or a package is missing, use a Python environment with the packages in `requirements.txt`.
3. Open http://127.0.0.1:8765/ in your browser.
4. Select **Continuous: combined held-out CSV**, choose a speed such as **25 rows / second**, and click **Start replay**. This mode uses the bundled combined CSV automatically; the Recording dropdown is ignored.
5. The replay moves through all 13 held-out recordings and repeats at the end until you press **Pause**. Watch the status, score and alert list. **Resume** continues from the paused position. Starting a new replay resets the displayed counts.
6. To show one short transition instead, choose **FDIA3_5**, select **Normal → attack → normal (demo)**, choose **2 rows / second**, and click **Start replay**. That single-recording replay stops after the final normal window.

For a demonstration of the original held-out test, try these examples:

| Family | Example recording |
|---|---|
| FDIA1 | FDIA1_2 |
| FDIA2 | FDIA2_0 |
| FDIA3 | FDIA3_3 |
| FDIA4 | FDIA4_2 |
| TDA1 | TDA1_1 |
| TDA2 | TDA2_4 |

The development group is available for demonstration, but its normal rows were used during model building. Results on those recordings must not be presented as independent test performance.

## What to look for

- **Current detector status** shows `Alert` when the anomaly score is strictly greater than the fixed threshold, approximately **0.9000**. It shows `Normal` for rows that do not cross it. A model can miss an attack or alert on a normal row.
- **Anomaly score** is the reconstruction-error rank relative to normal calibration scores, on a 0–1 scale. It is not an estimated probability of attack. The dashed line in the graph is the alert threshold.
- **Recorded label** shows the dataset's `normal`, `fdia`, or `tda` label for comparison. Labels do not enter the model input or determine the alert.
- **Alert rows** counts flagged rows since the replay started, including repeated passes. It is not a count of distinct attacks. **Recent alerts** identifies the original recording, row number, frame number, score, and recorded label.
- **Replay progress** shows rows processed and pass number in continuous mode. The current recording is displayed below it. The chart shows up to the last 120 rows; its horizontal direction is replay order, not real clock time.

The **Normal → attack → normal** option plays a contiguous section containing up to 20 normal rows immediately before the first labeled attack, the full attack, and up to 20 normal rows immediately afterward. It uses labels only to select the presentation window. The selected `FDIA3_5` window has 20 normal rows, 79 attack rows, and 20 normal rows; the model flags 0, 79 and 0 rows respectively. Other recordings can behave differently, including missed attacks or false alarms. If the chosen recording has no normal rows on either side, the dashboard explains that the selected demo window is unavailable.

The **Near labeled attack** option starts 15 rows before the first labeled attack and then continues through the rest of the recording. Both shortcuts use labels to choose the display window, not to decide alerts. Start from the beginning to show the full sequence. A model will not necessarily alert at every labeled attack row.

## The combined CSV

The package includes the combined file for inspection in a spreadsheet or notebook. It is assembled from the original held-out recordings in this order: `FDIA1_2`, `FDIA1_4`, `FDIA2_0`, `FDIA2_4`, `FDIA2_5`, `FDIA3_3`, `FDIA3_5`, `FDIA4_2`, `FDIA4_5`, `TDA1_1`, `TDA1_2`, `TDA2_4`, `TDA2_5`. Rows remain in their original frame order within each recording. Frame numbers can restart at a boundary. The combined file does not represent one uninterrupted grid capture or introduce new attacks. There is no upload option; the dashboard reads the bundled CSV directly.

## Optional alternative: Grafana

The recommended presentation uses EPIC Grid Watch by itself. Grafana is optional; it displays the same alerts and does not control replay.

1. Keep the replay server running, then double-click `Start_Grafana.bat`. If compatible workspace copies are unavailable, the first run downloads official Grafana OSS 11.6.3 and Prometheus 3.2.1 Windows ZIPs (about 369 MB total) into the `runtime` folder. It needs internet access and disk space. Later starts reuse the files.
2. Open http://127.0.0.1:3000/d/epic-grid-watch/epic-grid-watch-replay-demo.
3. Return to EPIC Grid Watch, choose **Continuous: combined held-out CSV**, and start replay. Prometheus samples its outputs every second; Grafana refreshes every second. Allow for sampling and display delays at each transition.
4. Watch **Current recording**, **Current anomaly score**, **Fixed alarm threshold**, **Detector status** (`NORMAL` or `ALERT`), **Alert rows in replay**, and the score graph. `Recorded attack label` is separate ground truth.

Grafana's graph uses wall-clock replay time and may include points from previous replays. Select a shorter time range or refresh after starting a new run. Since Grafana samples periodically, a short-lived alert can be missed in its current-status panel; the EPIC dashboard retains the most recent flagged rows and counts all flagged rows in the replay. Grafana is a display for the same detector, not a separate model or an email/SMS alert system.

The services listen on local ports 8765, 9090 and 3000; Grafana allows anonymous local viewing. If a port is already occupied, resolve the conflict before starting. To stop the detector, press Ctrl+C in its terminal. Grafana and Prometheus are portable background processes, not installed Windows services; stop only processes started for this demo when finished.

## Check the original notebook results

Run `python verify_results.py` from this folder. It scores the 13 held-out runs and should report TN=4,341, FP=34, FN=12, TP=2,729, recall 99.56%, overall normal FPR 0.78%, precision 98.77%, F1 99.16%, and average precision 0.9972. This is the same model and threshold used by the dashboard. The 90th-percentile operating point was highlighted after test results were inspected, so the comparison is exploratory. It does not establish incident-level or external-system performance.

## Dependencies and limitations

The included standalone `epic_autoencoder.joblib` was generated by the supplied notebook using scikit-learn 1.9.1, NumPy 2.5.3, pandas 3.0.5 and joblib 1.6.0. To install those versions in a compatible Python environment, use `python -m pip install -r requirements.txt`. Serialized scikit-learn models are not guaranteed to work across package versions; retrain and export from the supplied notebook in the new environment if necessary, then run `verify_results.py`. Load only trusted joblib files.

Processing uses causal features within each recording, but normal-labeled training rows may include temporal information influenced by earlier attack measurements. FDIA2 test attacks have a distinctive frozen-angle pattern. Further independent testing is needed.

For a single recording, first choose a single-recording option under Start position; the Recording menu will then become available. For the combined stream, choose Continuous. Replay is recorded data, not a live grid feed.
