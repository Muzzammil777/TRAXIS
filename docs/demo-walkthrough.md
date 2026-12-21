# TRAXIS 2.0 conference walkthrough

Open the dashboard, unlock Settings as an administrator, and switch on **Demo Mode** under **Presentation**. The demo starts on Operations. Allow about three minutes for automated scenes and add time for audience discussion at the three pauses. Use **Next** to shorten an automatic scene.

| Scene | What to show |
|---|---|
| Operations and citizen report | Four fictional camera clips are available. The report was filed at 10:20 after the vehicle appeared on camera. |
| Historical search | At the first pause, choose **10:00 to 10:20 · Include North Gate** and continue. The archive returns evidence captured before the report. |
| Photo search and evidence review | The photo ranking is a scripted example. At the second pause, verify Camera B before Camera A, then dismiss C and D. C reads a different plate. D has an unreadable plate and limited appearance evidence. |
| Confirmed sightings and coverage | Open pin 2 to inspect Camera B evidence. Explain that A precedes B by 4 minutes and 2 seconds in the capture timeline. The lines connect observations. The road between them is unknown. Camera B going offline then removes East Gate coverage in the simulated network. |
| Traffic and owner update | Show four passages, two distinct readable plates, and one unreadable passage. The owner update is simulated. |
| Recovery | At the third pause, choose verified recovery, then select **Finish demo**. Leave the result on screen for questions. Use **Replay** for another run or **Exit to Settings** to return to the workspace. |

## How the demo and real historical search work

```mermaid
flowchart LR
  Settings["Administrator Settings"] --> Demo["Browser-only fictional scenario"]
  Demo --> Bundle["Bundled clips, evidence and schematic map"]
  Intake["Staff intake or citizen report approval"] --> Investigation["Case search window"]
  Camera["Windows camera worker"] --> Ingest["Sighting intake"]
  Ingest --> Archive["Saved raw evidence and capture times"]
  Archive --> Investigation
  Investigation --> Review["Shared incident queue"]
  Ingest --> Review
  Review --> Verified["Human-confirmed timeline"]
  Verified --> Update["Explicit owner update request"]
```

The historic search uses saved OCR and timed observations. Photo matching and camera blind-spot analysis in the walkthrough use scripted examples. Measure model accuracy and physical camera coverage separately before presenting them as operational results.

## Record a backup on a development machine

Use the disposable PostgreSQL setup in the README, a local Chromium browser and Playwright FFmpeg. On a development machine that uses Playwright's own Chromium and FFmpeg, run:

```bash
python -m playwright install chromium ffmpeg
mkdir -p rehearsal
TRAXIS_SCREENSHOTS="$PWD/rehearsal" \
TRAXIS_DEMO_RECORDING="$PWD/rehearsal/traxis-fictional-demo.webm" \
python scripts/check_investigation_demo.py
```

The fixture opens a fresh browser, plays the bundled scenes, and exercises all three presenter decisions. It checks for API requests from the moment Demo Mode starts. The recording includes only the synthetic fixture and has no audio. For the panel, keep the recording and the tab open on the presentation laptop.
