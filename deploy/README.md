# Exposing the Regent prototype (Nginx + tunnel)

This exposes the local demo to your manager over an **HTTPS tunnel**, behind an
Nginx reverse proxy and a shared **Basic Auth** login. It is a temporary demo setup,
not production hosting.

```
Manager's browser ──HTTPS──▶ tunnel (ngrok/cloudflared) ──▶ Nginx :80
                                                              ├─ /       → Streamlit :8501
                                                              └─ /api/…  → FastAPI  :8000
```

## ⚠️ Security notes (read once)
- The app's **admin role is self-asserted** (an `X-Regent-User` header, no password).
  Basic Auth here is the only barrier stopping the public from acting as admin,
  uploading documents, and **spending your Azure credits**. Keep it on.
- Use a **strong, random Basic Auth password**. Share it and the URL only with your manager.
- **Stop the tunnel when the demo is over.** Don't leave it running unattended.

## 1. Start the two services (bind to localhost only)
```powershell
docker compose up -d
regent serve                                   # FastAPI on 127.0.0.1:8000
streamlit run ui/regent_ui.py --server.port 8501 --server.address 127.0.0.1 `
  --server.headless true --server.enableCORS false --server.enableXsrfProtection false
```

## 2. Install Nginx (Windows) and add the config
- Download Nginx for Windows, unzip to `C:\nginx`.
- Copy `deploy/nginx.conf` to `C:\nginx\conf\nginx.conf`.

## 3. Create the Basic Auth password file
Nginx reads `C:\nginx\conf\.htpasswd`. Generate it (pick your own user + a strong password):
```powershell
python -c "import hashlib,base64; u='manager'; p='CHANGE-ME-STRONG'; open(r'C:\nginx\conf\.htpasswd','w').write(u+':{SHA}'+base64.b64encode(hashlib.sha1(p.encode()).digest()).decode()+'\n')"
```
> `{SHA}` is a demo-grade scheme (unsalted). Fine for a short, watched demo with a strong
> random password; not for long-term use.

## 4. Start Nginx
```powershell
cd C:\nginx
start nginx          # start
nginx -s reload      # after config changes
nginx -s stop        # stop
```
Test locally first: open `http://localhost/` — you should get a login prompt, then the UI.

## 5. Open the HTTPS tunnel
Either tool gives a public HTTPS URL that forwards to Nginx on port 80:
```powershell
ngrok http 80
# or
cloudflared tunnel --url http://localhost:80
```
Send your manager the printed **HTTPS URL** + the **Basic Auth username/password**.

## Teardown
Stop the tunnel (Ctrl+C), then `nginx -s stop`, then the Streamlit and `regent serve`
windows (Ctrl+C), and optionally `docker compose stop`.
