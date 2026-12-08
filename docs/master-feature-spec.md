# **Traxis – Complete Project Feature List**

Based on the project discussions, IEEE conference paper discussions, prototype planning, **Problem Statement ID 26127**, and the project assistance document, Traxis should be developed as a **centralized AI-powered multi-camera vehicle tracking, urban traffic analytics and intelligent surveillance platform.**

Traxis should go beyond traditional ANPR systems that simply recognize number plates. It should connect multiple cameras, maintain vehicle activity histories, reconstruct trajectories, analyse traffic patterns and notify authorities about blacklisted vehicles.

## **TRAXIS**

Intelligent Urban Traffic Monitoring System

**AI & ANPR**

Vehicle recognition

**Trajectory Tracking**

Multi-camera tracking

**Traffic Intelligence**

Urban traffic analytics

**Intelligent Alerts**

Blacklist and anomaly detection

## **1. Centralized multi-camera management**

The system should integrate geographically distributed cameras into a single platform.

- Multiple camera integration.
- Live CCTV video stream support.
- Recorded video upload and processing.
- Simulated camera feed support.
- Camera registration and configuration.
- Unique camera identification.
- Camera location and GPS coordinates.
- Camera online/offline status.
- Centralized video processing.
- Camera-wise detection history.

The initial prototype consists of four camera nodes.

| Camera ID | Location            |
| --------- | ------------------- |
| Camera A  | Gandhigramam        |
| Camera B  | Sungagate           |
| Camera C  | Thanthonimalai Arch |
| Camera D  | Karur               |

The architecture should allow additional cameras to be integrated in the future.

## **2. AI-powered vehicle detection and ANPR**

The AI engine should automatically detect vehicles and extract their registration numbers from camera feeds.

Illustration of vehicle detection and number plate recognition

| Feature                        | Purpose                                                       |
| ------------------------------ | ------------------------------------------------------------- |
| Vehicle detection              | Identify vehicles in camera frames                            |
| Vehicle localization           | Identify vehicle bounding boxes                               |
| License plate detection        | Locate the registration plate                                 |
| Optical Character Recognition  | Extract registration characters                               |
| Plate validation               | Validate and normalize recognized text                        |
| Image preprocessing            | Improve recognition under poor conditions                     |
| Confidence scoring             | Measure recognition reliability                               |
| Multi-vehicle detection        | Process multiple vehicles in a frame                          |
| Duplicate detection prevention | Avoid repeated entries for the same vehicle passage           |
| Vehicle classification         | Classify cars, bikes, buses and trucks — proposed enhancement |
| Image evidence                 | Store captured vehicle and plate images                       |

The recognition engine should handle varying lighting, motion blur, angled plates, poor weather and dirty or damaged number plates.

**Target OCR accuracy: greater than 90%**, as specified in the original problem statement. This is a target, not an experimentally verified result.

LocateAnything, which was discussed and tested earlier, can be evaluated as part of the vehicle localization pipeline.

## **3. Centralized vehicle activity database**

Every vehicle detection should be permanently recorded as a historical event rather than overwriting previous detections.

**TN38AB1234**

Example vehicle identity

3 detections

1. **Camera A – Gandhigramam**

   10:05:20 AM · Detection 001
2. **Camera B – Sungagate**

   10:12:45 AM · Detection 002
3. **Camera D – Karur**

   10:18:30 AM · Detection 003

Each detection record should contain:

| Data field       | Description                       |
| ---------------- | --------------------------------- |
| Detection ID     | Unique event identifier           |
| Plate number     | Recognized registration number    |
| Camera ID        | Detection source                  |
| Location         | Camera's geographical location    |
| Timestamp        | Date and time of detection        |
| Direction        | Travel direction, where available |
| OCR confidence   | Recognition confidence            |
| Vehicle image    | Captured visual evidence          |
| Vehicle type     | Optional classification           |
| Blacklist status | Whether the plate is blacklisted  |

The central database should maintain separate entities for cameras, vehicles, detection events, road connections, blacklist records and alerts.

## **4. Multi-camera vehicle trajectory tracking**

This is one of the primary features that differentiates Traxis from a conventional ANPR system.

- Search vehicles using their registration number.
- Retrieve complete historical detections.
- Track a vehicle across multiple cameras.
- Reconstruct chronological travel trajectories.
- Display the last detected location.
- Display the first and last detection timestamps.
- Calculate travel duration.
- Filter travel history by date and time.
- Visualize vehicle movement on a GIS map.
- Replay historical vehicle movement.
- Support incomplete camera detections.
- Validate road-aware camera transitions.

### **Road-aware trajectory reconstruction**

Detected trajectory

Alternative route

**Reconstructed trajectory: A → B → D**

Conceptual road network from the project assistance document, not an actual geographic map.

The vehicle does not need to pass through Camera C to reach Camera D. Traxis should understand valid road connections rather than simply assuming that every vehicle travels through every camera.

## **5. GIS-based interactive map**

The GIS map should be the central visual component of the application.

[GPSWOX GPS fleet tracking review | TechRadar](https://images.openai.com/static-rsc-4/a1FNK5WEq1gQqGrF1Lhh2zJ5GeUJhmtbmEL1NHCgRWrlFG0lVXzt_9MSLxOi9aMWwtv3wWjOSiWG3AmhChYM6SegYTS4ny8sSNCYpWOshKeMQVuD39gPyX8JryNLgQgUvlB8vn3Ptd_cKoLxePteS6FzWeS0YRSYo57-n9--mxQ?purpose=inline)

[ë¼ë¯¸ë©(Lamilab)](https://images.openai.com/static-rsc-4/2RZju6yxHQ8Fn9IREypuvj3B6OJA3hu4N6qfWjInejDLqWie4zp9au2k3yvgRkoa757opsumadom_wC8j1eNbWQI8MkH00x4F2q22p7LAvrvABFZuvetpFV4K-WgErdYFz0IzkhK9h1-6y6eaEfWeB9YzXfKtxWEV0oyewFZyxg?purpose=inline)

[预判拥堵，主动管控：AI+交通如何成为“火眼金睛”？\_上观新闻](https://images.openai.com/static-rsc-4/4vvYCEHCh8T2Na85L9Sedlc_LYfaSplzt1bGAGg62vnCktP3ZmLekenpfwAcJV3LqOXU-34f9tmg4cg6E0C3wgPWp0P5G3lQaEgR7jPd8wSjsXThIbYStKhqFC_uQ5CAAmCzZqGtW2fTmwtGZ_qkD6-lJR4eJZ08MakeHFiFy2E?purpose=inline)

17

Visual references for the proposed Traxis GIS interface.

| Feature                    | Functionality                               |
| -------------------------- | ------------------------------------------- |
| Camera markers             | Show all registered camera locations        |
| Road network               | Show valid camera-to-camera connections     |
| Vehicle trajectory         | Highlight the selected vehicle's path       |
| Last detected location     | Show the most recent observation            |
| Traffic visualization      | Display aggregate traffic movement          |
| Congestion indicators      | Highlight congested road segments           |
| Traffic heatmaps           | Visualize high-traffic regions              |
| Blacklist highlighting     | Highlight blacklisted vehicle detections    |
| Interactive camera markers | View camera details and statistics          |
| Map filters                | Select traffic, cameras, vehicles or alerts |
| Historical playback        | Visualize movement during a selected period |

## **6. Macro traffic flow and movement analytics**

Unlike individual vehicle tracking, this module analyses the combined movement of all vehicles detected across the camera network.

Illustrative traffic analytics dashboard — sample data only

Total unique vehicles

# **1,248**

Active cameras

# **4/4**

Average estimated speed

# **38 km/h**

Congested routes

# **1**

**Hourly traffic volume**

01002003004006 AM8 AM10 AM12 PM2 PM4 PM6 PM8 PM

**Route-wise traffic movement**

Camera A → B

**245 vehicles**

Camera B → C

**120 vehicles**

Camera B → D

**320 vehicles**

The traffic analytics module should contain the following features:

| Feature                     | Description                                                            |
| --------------------------- | ---------------------------------------------------------------------- |
| Vehicle counting            | Count vehicles passing through cameras                                 |
| Unique vehicle counting     | Avoid counting the same plate as multiple unique vehicles              |
| Traffic volume              | Vehicles passing within a selected period                              |
| Traffic density             | Estimate vehicle concentration                                         |
| Route utilization           | Identify frequently used routes                                        |
| Origin-destination analysis | Analyse observed movement between camera locations                     |
| Congestion detection        | Identify potential traffic bottlenecks                                 |
| Peak-hour analysis          | Identify high-traffic periods                                          |
| Average speed estimation    | Use road distance and elapsed travel time where reliable               |
| Traffic flow trends         | Hourly, daily and weekly patterns                                      |
| Traffic heatmaps            | Visualize traffic concentration geographically                         |
| Camera-wise analytics       | Compare traffic across camera locations                                |
| Vehicle type distribution   | Analyse different vehicle categories, if classification is implemented |

Traffic density, congestion and speed should be estimated using appropriate data and methods rather than assumed solely from vehicle counts.

## **7. Blacklist vehicle management**

This module allows authorized operators to register vehicles that need to be monitored.

- Add vehicles to the blacklist.
- Remove or update blacklist records.
- Specify the reason for blacklisting.
- Assign alert priority.
- Automatically check every new ANPR detection against the blacklist.
- Retrieve the complete historical activity of a blacklisted vehicle.
- Highlight blacklisted vehicle trajectories.
- Maintain previous blacklist detection records.
- Filter active and inactive blacklist entries.

Proposed blacklist categories include stolen vehicles, vehicles under investigation and other vehicles designated by authorized authorities.

## **8. Real-time alert and notification system**

Whenever a blacklisted vehicle is detected by any connected camera, Traxis should immediately generate a notification for the operator.

### **Blacklisted vehicle detected**

Example real-time notification

High priority

Registration number

## **TN38AB1234**

Detected camera

**Camera B**

Location

**Sungagate**

Detection time

**10:12:45 AM**

OCR confidence

**97.8%**

Reason

**Stolen vehicle**

New detection requires operator verification.

| Notification feature             | Priority           |
| -------------------------------- | ------------------ |
| Real-time dashboard notification | Mandatory          |
| Alert notification popup         | Mandatory          |
| Alert history                    | Mandatory          |
| Vehicle and camera details       | Mandatory          |
| GIS map highlighting             | Mandatory          |
| Unread alert counter             | Recommended        |
| Audible alert                    | Recommended        |
| Alert acknowledgement            | Recommended        |
| Alert priority levels            | Recommended        |
| Email notification               | Optional           |
| SMS notification                 | Optional           |
| Mobile push notification         | Future enhancement |

An alert should be generated when the vehicle is detected at another camera as well, while preventing repeated alerts from consecutive frames of the same passage.

## **9. Suspicious route and anomaly detection**

Traxis should identify unusual movement patterns using historical vehicle activity and the road network graph.

| Anomaly                   | Description                                                             |
| ------------------------- | ----------------------------------------------------------------------- |
| Invalid camera transition | Observed movement inconsistent with the configured network              |
| Unusual travel time       | Unexpectedly short or long travel duration                              |
| Repeated movement         | Repeated travel along the same route                                    |
| Possible duplicate plate  | Same plate detected at distant locations within an implausible interval |
| Unexpected route          | Movement significantly different from an established pattern            |
| Unusual traffic activity  | Significant deviation from normal traffic conditions                    |

This should be considered an **advanced implementation module**. Anomalies are indicators for human review, not proof of illegal or suspicious behaviour. Missing detections and OCR errors must also be considered.

## **10. Historical search and reporting**

The platform should allow operators to access previously collected information.

- Search by registration number.
- Search by camera and location.
- Date and time filtering.
- Historical vehicle activity.
- Historical traffic statistics.
- Previous blacklist alerts.
- Detection image evidence.
- Vehicle movement reports.
- Traffic analytics reports.
- CSV and PDF report export as proposed enhancements.

## **11. Centralized administrative dashboard**

The dashboard should be designed as a complete traffic monitoring control centre rather than just a model demonstration.

## **TRAXIS**

Overview

Cameras

Detections

Tracking

Live map

Analytics

Blacklist

Alerts

Reports

Settings

**Traffic overview**

Vehicles

## **1,248**

Cameras

## **4/4**

Alerts

## **3**

Routes

## **3**

[SIG pour les opérations sur les routes et autoroutes | Améliorer les opérations de circulation | Esri France](https://images.openai.com/static-rsc-4/FUVEWhsqU0Cx46Bi0LyxBj-bICxWzWI_yybVp_OyjqRpI8yLqbbLnAi8uTD2IjtMHdoDBZdBeWux0dI2EK-C4yEb3lb3NHBA3WmwUlotWECzIEuN93u7dkMoks0LVjib6675Q83KFaMg3mpGbuPC24PVEVw2PWMMLv5rmmnekec?purpose=inline)

[esrifrance.fr](https://www.esrifrance.fr/fr-fr/solutions/secteurs-d-activite/transports/routes-autoroutes/domaines-d-application/operations?utm_source=chatgpt.com)

Traffic movement

Proposed dashboard layout with illustrative data

### **Recommended application pages**

| Page                 | Main purpose                               |
| -------------------- | ------------------------------------------ |
| Overview             | Overall system statistics                  |
| Camera Management    | Register and monitor cameras               |
| Live Monitoring      | Process and view camera feeds              |
| Detection History    | View individual ANPR events                |
| Vehicle Tracking     | Search plates and reconstruct trajectories |
| GIS Map              | Visualize geographical movement            |
| Traffic Analytics    | Analyse city-wide traffic                  |
| Blacklist Management | Manage monitored vehicles                  |
| Alert Centre         | Receive and review notifications           |
| Reports              | Generate historical reports                |
| Settings             | Configure system parameters                |

## **12. User management and system security**

These are recommended supporting features for making Traxis a usable software platform.

| Feature                   | Purpose                                         |
| ------------------------- | ----------------------------------------------- |
| Secure login              | Prevent unauthorized access                     |
| Role-based access control | Separate administrator and operator permissions |
| User management           | Manage authorized users                         |
| Audit logs                | Record important system activities              |
| Protected API endpoints   | Secure backend services                         |
| Data encryption           | Protect sensitive information                   |
| Data retention policies   | Control how long detection records are retained |
| Database backup           | Prevent data loss                               |
| System health monitoring  | Identify camera or processing failures          |

Vehicle tracking and blacklist operations should be restricted to authorized users and legitimate purposes.

# **Complete Traxis system workflow**

# **Feature implementation priorities**

Considering that Traxis is a final-year project, I would divide the implementation into three levels.

### **Implementation checklist**

Mark features as your team completes them.

# **0/33**

**Phase 1 — Core working prototype**

0/14

Four camera feed integration

AI vehicle detection

License plate detection

OCR and ANPR

Detection validation and deduplication

Centralized detection database

Vehicle activity history

Registration number search

Road-aware trajectory reconstruction

GIS trajectory visualization

Vehicle counting and basic traffic analytics

Blacklist management

Real-time blacklist notifications

Centralized web dashboard

**Phase 2 — Complete project**

0/11

Live camera stream integration

Traffic density and heatmaps

Origin-destination analysis

Average speed estimation

Congestion and bottleneck detection

Historical trajectory playback

Suspicious route anomaly detection

Alert acknowledgement and history

Date and time filters

Report generation

User authentication and access control

**Phase 3 — Future enhancements**

0/8

Vehicle colour and type recognition

Appearance-based vehicle re-identification

Predictive traffic analytics

Predictive vehicle movement

Email and SMS notifications

Mobile application

Large-scale camera deployment

Distributed and edge AI processing

&#x20;Copy feature checklist

# **What makes Traxis different?**

| Traditional ANPR system      | Traxis                                            |
| ---------------------------- | ------------------------------------------------- |
| Recognizes number plates     | Recognizes plates and maintains vehicle histories |
| Individual camera processing | Centralized multi-camera processing               |
| Isolated detection records   | Connected vehicle activity records                |
| Limited movement information | Road-aware trajectory reconstruction              |
| Basic vehicle counting       | Macro-level traffic analytics                     |
| Limited geographical context | Interactive GIS visualization                     |
| Manual vehicle monitoring    | Automated blacklist monitoring                    |
| Basic alerts                 | Real-time detection and anomaly alerts            |
| Camera-centric system        | Vehicle-centric and traffic-centric intelligence  |

## **Final project scope**

Traxis should ultimately answer six important questions:

| Question                                 | Responsible module  |
| ---------------------------------------- | ------------------- |
| Which vehicle was detected?              | AI and ANPR         |
| Where was the vehicle detected?          | Camera management   |
| Where has the vehicle travelled?         | Trajectory tracking |
| How is traffic moving across the city?   | Traffic analytics   |
| Has a blacklisted vehicle been detected? | Alert system        |
| Is there an unusual movement pattern?    | Anomaly detection   |

**My recommendation is to build Traxis as one integrated working platform with these six capabilities**, rather than developing several disconnected AI demonstrations.

### **Sources and scope clarification**

This feature specification is consolidated from:

- Problem-statement.txt — BEL Problem Statement ID 26127.
- Assistance.txt — authoritative Traxis project requirements.
- Previous prototype planning discussions.
- IEEE conference paper and experimental evaluation discussions.
- Centralized AI architecture discussions.
- The previous requirement to notify users whenever a blacklisted vehicle is detected.

The additional administrative features, reporting tools, notification channels, dashboard layout and implementation phases are my proposed design decisions. They are not all explicitly mandated by the original problem statement.

The actual implementation status, OCR accuracy, precision, recall, IoU and full multi-camera trajectory evaluation have not been independently verified. Therefore, this should be treated as the **master feature specification for what Traxis should become**, rather than a list of features already completed.