# HTTPS for Digital You (ready to enable)

Today the backend is `http://103.177.241.50:1123` — no encryption.
On mobile data / outside networks, the login password and any pasted
tokens travel as plain text. **Until HTTPS is on: paste tokens only on
home Wi-Fi, never on mobile data.**

A real certificate needs a domain name — it cannot be issued for a
bare IP. Everything below is ready; only the domain is missing.

## Steps (when you have a domain)
1. DNS: add an A record, e.g. `digitalyou.yourdomain.com` -> `103.177.241.50`.
2. MikroTik: forward TCP **80** and **443** to Ubuntu VM `192.168.9.198`
   (same style as the existing 1123 forward; do not remove other rules).
3. On VM 20: install Caddy, copy `deploy/Caddyfile.example` to
   `/etc/caddy/Caddyfile`, replace the example domain, reload Caddy.
   Caddy fetches a free Let's Encrypt certificate automatically.
4. Set `PUBLIC_BASE_URL=https://digitalyou.yourdomain.com` in
   `backend/.env` and restart the backend.
5. In the app: Settings/servers -> Add server ->
   `https://digitalyou.yourdomain.com`, test, select it, log in.
6. After HTTPS works, close the public 1123 forward on MikroTik so
   only 443 is open. Keep LAN `http://192.168.9.198:1123` for home use.

## Self-signed (LAN test only)
The Caddyfile example includes a commented `tls internal` block.
Self-signed certificates make browsers/apps warn; use only on LAN,
never as the public solution.

## App behaviour
The app accepts `https://` servers today. When a selected server is
plain `http://` on a public IP, the login screen shows a cleartext
warning. LAN addresses do not warn.
