# TRAXIS three-week vehicle tracking and recovery project plan

TRAXIS helps a control-room operator answer three questions about a reported vehicle. Where was it last observed? What sequence of sightings supports that conclusion? Has the owner received a verified update? The three-week release will demonstrate this workflow on a local laptop with two cameras, an operator workstation and one team-controlled email inbox.

# From missing report to owner update

1. **Open a case.** Record a case ID, plate, vehicle description, optional reference photo, reported time, last known place and verified owner contact. Keep the owner’s reported location distinct from camera evidence. Restrict owner details to authorized case staff.

2. **Monitor the watchlist.** Give entries a category, reason and active period. A missing-vehicle entry links to a case. A separately flagged vehicle generates an operator incident. Owner messaging applies only to the linked missing case.

3. **Review a candidate sighting.** Group repeated frames from one camera passage. Display the raw OCR, normalized plate, confidence, vehicle image and plate crop. An operator compares the evidence with the report, confirms or dismisses the match, and records a reason. Uncertain reads stay in review.

4. **Calculate the observed trajectory.** Order confirmed sightings by capture time. Show numbered camera pins, elapsed time between successive sightings and the latest verified location with its timestamp. Mark the path between cameras as unknown. One observation yields a last-seen point. Flag camera clock uncertainty when it affects ordering.

5. **Notify the owner.** After confirmation, send an email with the case ID, observation time and control-room contact. Store a notification record keyed by case, sighting and channel. Show pending, submitted or failed. Show delivered only when a delivery receipt is available. Check the demonstration inbox to verify receipt.

6. **Close the case.** Record the operator, time and basis for verified recovery. A confirmed sighting and an email receipt are separate events. Closing the case stops future missing-case alerts and preserves its history.

# Control room and location setup

**Operations** keeps the two-camera wall, location filter, feed health and incident queue visible. An alert opens an evidence drawer beside the feeds. A frozen tile shows its last capture time and STALE. Recorded material carries a REPLAY label. Use readable timestamps, keyboard focus and status text alongside color.

**Missing Vehicle Cases** opens with case ID, plate, status and last verified sighting. Place the map and chronological sightings in the centre. Put evidence review and owner-notification status on the right. Plate Search opens the same evidence record. Keep personal contact details off the shared wall.

**Settings** lets an administrator add locations, register cameras, test a frame and select the local time zone. Karur and Gandhigramam are optional entries. A new campus gate should appear immediately in the location filter. Preserve a sighting’s original location if its camera later moves.

# Implementation

Use React and Tailwind for the console, FastAPI for case and monitoring APIs, PostgreSQL/PostGIS for camera placements and sightings, and protected image storage for evidence. Run each camera reader independently with bounded frame queues. Detect the vehicle and plate, run OCR and persist a passage before publishing its event to the UI. Support one tested live format and a local replay adapter.

Link each incident to its source sighting and watchlist entry. Record operator decisions in an audit history. Commit the approved notification request with the decision and process it in a background worker. Repeated clicks reuse that request. Reconcile an uncertain send before retrying. Limit view, review, configuration and owner-contact access by role.

# Three week delivery schedule

| Days | Build | Acceptance gate |
|---|---|---|
| 1–2 | Test two sources and OCR on the presentation laptop. Set aside labelled clips and test the email channel with a fictional case. | Both feeds run, a plate crop is readable and a test email reaches the team inbox. |
| 3–5 | Build configurable locations, camera tiles, case intake and passage storage. | Add a new site through Settings, open a case and retrieve a sighting. Disconnect one feed and observe the other continuing. |
| 6–8 | Implement watchlist categories, operator review, plate search, last-seen view and trajectory timeline. | Two confirmed sightings appear in capture order. Dismissing a false match leaves the case history and owner inbox free of that sighting. |
| 9–10 | Complete email status, retry handling, audit history and case closure. Check console readability on the projector. Freeze features. | Confirm a sighting, receive one message, restart the app and recover the case decision and notification history. |
| 11–12 | Evaluate held-out clips and run both feeds for 30 minutes. Exercise ambiguous OCR, expired entries, disconnections and email failure. | Record exact plate reads per readable passage, missed passages, false matches, duplicate incidents, capture-to-display latency and reconnect time. |
| 13–15 | Fix blocking defects, repeat failed checks, package the setup guide and rehearse twice from a clean start. | Complete the full case demonstration on the presentation laptop, including one rehearsal with a disconnected camera. |

# Final demonstration

Create a location suggested by the panel. Register two cameras and open a fictional missing-vehicle case. Use labelled replay to show North Gate at 10:14:08 followed by East Gate at 10:18:36. Open the case and show the latest observation, the supporting images and the calculated interval of 4 minutes 28 seconds. Confirm the match, show the email arriving in the team inbox, then verify recovery separately and close the case.

Release checks include zero owner emails for dismissed or flagged-only sightings, one message for repeated confirmation of the same sighting, visible failure status during a failed send, and no new missing-case alerts after closure. Demonstrate recovery from an offline feed and persistence after restart. Additional camera formats, road-route prediction, speed estimates, SMS and advanced analytics are later work.



## Deployment decision
Use hosted Supabase PostgreSQL and private Supabase Storage during development and deployment. Deploy the dashboard and API on Render and run camera capture and OCR on the laptop.
