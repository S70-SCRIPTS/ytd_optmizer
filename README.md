# YTD Optimizer — GitHub Deploy Build

This folder is ready to push to a GitHub repository and deploy as a public web app.

## Deploy from GitHub (Render)
1. Create a new GitHub repository and upload the **contents of this folder**.
2. Sign in to Render and choose **New → Blueprint**.
3. Connect your GitHub repository. Render detects `render.yaml` and creates the Python web service.
4. Wait for the deploy, then open the `onrender.com` URL.

GitHub Pages alone cannot run this app: YTD parsing and writing require the Python `texfury` backend. This Render blueprint hosts that backend while GitHub stores the source code.

## Compression controls
Per-texture and bulk **2× / 3× / 4× less** presets, aspect-ratio preservation, mipmap regeneration, and manual pixel dimensions.

## Hosting limitations
The included Render service uses an ephemeral filesystem. Uploaded YTD sessions are temporary and can disappear when the service restarts or redeploys. Do not use it for confidential files; use the Local build for private or very large YTDs. Public hosting may have memory, request-size, and execution-time limits. For persistent multi-user production use, add private object storage and authentication before exposing it broadly.

## Local fallback
You can also run this folder on Windows with `run_windows.bat`.
