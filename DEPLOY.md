# Deploy VideoIQ

## Render deployment (browser-based)
1. Create a GitHub repository and upload the files in this folder.
2. In Render, choose **New → Blueprint** and connect that repository.
3. Render detects `render.yaml`. Create the service.
4. Add `GEMINI_API_KEY` when prompted if you want Gemini AI review. Leave it unset to use the heuristic fallback.
5. Wait for deployment, then open the generated `https://...onrender.com` URL.

Notes:
- Render free instances may sleep when idle and take time to wake.
- Free hosting quotas and terms can change. A public deployment needs a host account and repository access.
- Never put API keys in GitHub source files. Add them as host environment secrets.
- The app currently performs metadata extraction and transcript retrieval on the server. Use responsibly and respect YouTube terms, copyright, and rate limits.
