# Q-See 8-Channel DVR Web & Desktop Viewer

A modern, high-performance cross-platform desktop and web monitoring application built to revive legacy **Q-See 8-channel analog DVRs** (Dahua OEM, Firmware version `2.616.QS01.1`). 

Because official manufacturer support for these legacy devices has ended, web plugins no longer function in modern browsers, and proprietary client applications are defunct, this application bridges the gap—providing a secure, lightning-fast web dashboard and native desktop executables.

---

## 🚀 Key Features

* **Real-Time RTSP Pipeline:** Optimized OpenCV and FFmpeg backend worker threads enforcing TCP transport and frame buffer minimization (`CAP_PROP_BUFFERSIZE = 1`) to eliminate startup lag.
* **Dual-Stream Architecture:** Automatically utilizes low-resolution sub-streams (`subtype=1`) for efficient multi-camera grid viewing and instantly switches to HD main-streams (`subtype=0`) when expanding a camera to maximum fullscreen with a clean minimize button.
* **Responsive Smart Grid:** Automatically scales, rearranges, and flows tiles based on your browser viewport size, with the ability to toggle individual cameras on or off from the settings panel.
* **Secure Authentication & User Management:** Built-in session security with default `admin:admin` credentials, allowing administrators to update passwords and manage additional users via the settings interface.
* **Motion-Triggered Screenshots:** Watches the live sub-streams for movement, saves timestamped stills, and offers a filterable event library with select-all/bulk delete. Clicking a still jumps straight into the DVR recording at that moment.
* **Recorded Playback:** Search the DVR hard drive by channel and time, with SD (4:3) / HD stream switching, seeking, pause/resume, and a "copy RTSP link" option for VLC (admins).
* **Cross-Platform Standalone Executables:** Packaged effortlessly via PyInstaller and automated GitHub Actions into click-to-run binaries for **Windows**, **macOS**, and **Linux**.

---

## 🛠️ Tech Stack

* **Backend:** Python, FastAPI, Uvicorn, OpenCV, NumPy, Pydantic, standard-library `scrypt` password hashing
* **Frontend:** Tailwind CSS (Dark Mode), HTML5, JavaScript (Fetch / MJPEG streaming)
* **Build / CI/CD:** PyInstaller, GitHub Actions

---

## 📡 RTSP Stream Structure

The application communicates with the Q-See DVR using standard Dahua-OEM RTSP endpoints:
```text
rtsp://[username]:[password]@[dvr_ip]:554/cam/realmonitor?channel=[1-8]&subtype=[0|1]
```
* `subtype=1`: Sub-stream (optimized for low-bandwidth multi-grid display)
* `subtype=0`: Main-stream (crystal-clear HD single/fullscreen view)

---

## 🎯 Motion Detection & Event Library

The always-on grid streams are also watched for movement. When a camera's picture changes, the app saves a JPEG with the channel name and timestamp burned into the image — no extra DVR connections are opened.

* Use the **Motion on/off** button in the header for a quick global toggle (admins only), or enable/disable it in **Settings → Motion detection**. The **Detect** checkbox next to each channel chooses which cameras to watch.
* **Only take screenshots during a daily window** sets a start/end time — useful for nights or when you're away. An end time earlier than the start runs the window overnight.
* **Sensitivity** (1–100) controls how small a change counts as movement; **Cooldown** limits screenshots to one per camera per N seconds; **Keep screenshots** prunes older events automatically.
* To stop a TV screen (or any other constantly changing area) from causing events, click **Set ignore zone** on that camera in Settings and drag a box over it in the snapshot. Up to four zones per camera; changes inside them are excluded from motion analysis.
* Open **Events** in the header to browse the library. Filter by camera and date, click a screenshot to play the DVR recording starting **10 seconds before** the event (the search covers 20 s before through 40 s after). Playback defaults to the **SD 4:3 sub-stream**; use the **SD / HD** buttons beside the player to switch streams. Admins can delete a single screenshot with its ✕ button, or use **Select → Select all** to choose individual screenshots / every screenshot matching the filters and delete them together. Deleting screenshots never touches the recordings on the DVR.
* Screenshots are stored in `events/` next to `dvr_config.json` (or in `%APPDATA%\QSeeDVR\events` for packaged builds) and are served only to logged-in users.

> **DVR clock offset:** screenshots are labelled with the computer's real time, but playback searches use the DVR's clock. If the DVR's time is wrong, set **DVR clock offset (minutes)** in Settings (DVR time = computer time + offset) so clicking a screenshot opens the recording at the right moment. Use **Clock offset (seconds)** to fine-tune when the DVR clock is off by only a few seconds (negative if the DVR clock is behind). Set both to `0` once the DVR clock is corrected.

---

## ▶️ Recorded Playback

The **Recorded Playback** panel searches the DVR's hard drive for a channel and time range (up to 24 hours). Times are entered in the **DVR's local clock** and converted to Dahua's `starttime`/`endtime` format server-side; credentials never leave the server.

* Playback defaults to the **SD sub-stream (`subtype=1`, 4:3)**. Use the **SD / HD** buttons beside the player to switch to the main stream (`subtype=0`) or back — switching restarts playback at the same position.
* Clicking a library screenshot automatically builds the search window (20 s before → 40 s after the event) and starts playback **10 seconds before** the event.
* MJPEG can't seek natively: dragging the seek bar, pausing, or resuming reopens the DVR stream at the selected moment. Pausing freezes the current frame and closes the RTSP session, so no DVR connection is held while paused.
* A maximum of **2 playback streams** can be active at once. Leaving the page closes the stream.
* Admins can enable **Show "Copy RTSP link"** in Settings to get a VLC-compatible URI containing the DVR password. Treat that link as a secret.

---

## ⚙️ Local Installation & Development

If you prefer running or developing the application locally from source:

1. **Clone the Repository:**
   ```bash
   git clone https://github.com/guyrendon-aix/qsee-dvr-viewer.git
   cd qsee-dvr-viewer
   ```

2. **Create and Activate a Virtual Environment:**
   ```bash
   python -m venv venv
   # On Windows PowerShell:
   .\venv\Scripts\Activate
   # On macOS/Linux:
   source venv/bin/activate
   ```

3. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the Application:**
   ```bash
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
   Open your browser and navigate to `http://127.0.0.1:8000`. Log in using the default credentials (`admin` / `admin`).

   > **Credentials:** `dvr_config.json` holds the DVR username/password and account password hashes. It is intentionally **not tracked in Git** — keep it on your machine and never commit it. If a copy containing real credentials was ever pushed to a public repository, rotate the DVR password and change the dashboard admin password.

5. **Run 24/7 with the Guardian Watchdog (optional):**
   `run_guard.py` starts the server on `0.0.0.0:8000` (reachable from your LAN) and automatically restarts it 3 seconds after any crash or unexpected exit.
   ```bash
   # On Windows PowerShell:
   .\venv\Scripts\python.exe run_guard.py
   # On macOS/Linux:
   venv/bin/python run_guard.py
   ```
   Restart events are timestamped in the console and in `run_guard.log`. Press `Ctrl+C` to stop the guard and the server cleanly.

   The guard doesn't poll. It sleeps until the server exits, then waits `GUARD_RESTART_DELAY` seconds (default `3`, allowed `1`–`300`) before restarting. If the server keeps failing right after starting, the wait doubles each time up to 60 seconds, and resets once the server stays up. To change the delay, copy `.env.example` to `.env` and set it there, or set it as an environment variable, which takes precedence:
   ```bash
   GUARD_RESTART_DELAY=5
   ``` Make sure nothing else is already using port 8000. LAN mode is for trusted networks only, so don't forward the port to the internet.

---

## 🌐 Remote Access (optional)

`run_guard.py` listens on `0.0.0.0:8000`, so the dashboard is reachable on the LAN at `http://<PC-LAN-IP>:8000`. To reach it from outside your home network:

1. Give the computer running the dashboard a **static LAN IP** (or a DHCP reservation in your router) so the forward never breaks.
2. In your router, add a port-forward: **external port** (choose an uncommon high port, e.g. `18080`) → **internal IP** `<PC-LAN-IP>` → **internal port** `8000`, protocol **TCP**.
3. On Windows, make sure the inbound firewall allows the Python interpreter running the server (an allow rule for `python.exe` on the relevant profile is enough). If you use a packaged build instead, add an allow rule for that executable.
4. Open `http://<YOUR-PUBLIC-IP>:<EXTERNAL-PORT>/` from a mobile network to test. If it doesn't connect, check whether your ISP uses CGNAT by comparing the WAN address shown in the router with the public IP reported by a site like `ipify.org`. For a changing public IP, use dynamic DNS.

> **Security warning:** the dashboard speaks plain HTTP and its session cookie is not marked `Secure`. Anyone on the path can see credentials, and the login throttle (5 failures per 5 minutes per IP) is only a basic protection. A VPN (Tailscale/WireGuard) or a reverse proxy with TLS (Caddy/Nginx + Let's Encrypt) is strongly recommended instead of a raw port forward. If you do forward directly: change the default admin password, use an uncommon external port, restrict the source IP in the router if your router supports it, and never expose the DVR itself. Only forward to a machine that is kept up to date and running the guardian, since sessions are in-memory and a restart signs everyone out.

---

### Windows launcher / auto-start after login

`start_dashboard.cmd` (in the repository root) is a double-clickable launcher. It starts `run_guard.py` in a minimized window and opens the dashboard in your browser. The watchdog has no time limit, restarts the server automatically after a crash, and logs events to `run_guard.log`. If the dashboard is already listening on port 8000, the launcher just opens the browser instead of starting a second copy.

To have it run automatically when you sign in (no administrator rights needed):

1. Press `Win+R`, type `shell:startup`, and press Enter.
2. Right-click `start_dashboard.cmd` → **Send to → Desktop (create shortcut)**, then move that shortcut into the Startup folder that opened in step 1.

An existing scheduled task named `QSeeDVRViewer` may also start Uvicorn at boot. Since the launcher checks port 8000 first, having both is harmless; if you want a single, reliable service, update that task (as Administrator) to run `venv\Scripts\python.exe run_guard.py` with no execution time limit.

---

## 🧩 Porting to other DVRs

The viewer, authentication, motion detection, screenshot library, scheduling and UI are DVR-agnostic. What ties the backend to a particular recorder is small and isolated:

| Concern | Where | Dahua / Q-See default |
| --- | --- | --- |
| Live RTSP path | `dvr_config.json` → `path_template` (editable in Settings) | `/cam/realmonitor?channel={channel}&subtype={subtype}` |
| Playback RTSP path | `app/routers/playback.py` → `PLAYBACK_PATH` | `/cam/playback?channel={channel}&subtype={subtype}&starttime={start}&endtime={end}` |
| Playback time format | `app/routers/playback.py` → `DAHUA_FORMAT` | `YYYY_MM_DD_HH_MM_SS` |
| Maximum concurrent playback streams | `app/routers/playback.py` → `MAX_SESSIONS` | `2` |

To support another legacy DVR (e.g. Clover or another OEM box), you generally need its live and recorded-playback RTSP URI formats and the timestamp format it expects, then adjust those constants. The `path_template` setting already covers the live feed without code changes. A future improvement would be a per-brand profile (live template + playback template + time format + session limit) selectable in Settings, so no code edits are needed.

---

## 📦 Automated Desktop Builds (GitHub Actions)

This repository includes a multi-platform matrix workflow (`.github/workflows/build.yml`) that compiles the app into standalone desktop binaries automatically whenever changes are pushed to GitHub.

1. Go to the **Actions** tab on your GitHub repository (`guyrendon-aix/qsee-dvr-viewer`).
2. Select the latest workflow run.
3. Download the build artifact matching your operating system:
   * `QSeeDVRViewer-Windows.exe`
   * `QSeeDVRViewer-macOS`
   * `QSeeDVRViewer-Linux`