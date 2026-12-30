# MiddlewareHandler

Browser -> https://GYM-BRANCH-DEVICE.middleware.yourdomain.com -> VPS (server) <- laptop (agent) -> device

The laptop connects out to the VPS, so the laptop's router needs no changes.

## 1. Domain
Add two A records pointing to your VPS public IP: `middleware` and `*.middleware`.
Use a subdomain like `middleware.` as the base, so the login cookie is not shared with your other sites.

## 2. VPS (Ubuntu/Debian with Nginx, other apps can stay as they are)
Needs Python 3.9+, MongoDB and Nginx. Run the commands as root. Replace `middleware.yourdomain.com` with your domain.

**Check first**
```
ss -ltnp | grep -E ':(8765|27017) '   # 8765 must be free; 27017 shows MongoDB is already there
nginx -t                              # the current Nginx setup must be valid
```
If 8765 is taken, pick another port and set it in both `server/config.json` and `deploy/nginx.conf`.

**Install the app** (upload the `server` and `deploy` folders to `/opt/middlewarehandler/` first)
```
apt install python3-venv certbot
python3 -m venv /opt/middlewarehandler/venv
/opt/middlewarehandler/venv/bin/pip install -r /opt/middlewarehandler/server/requirements.txt
```
Install MongoDB only if the server does not have it, and keep it on `127.0.0.1`.
Edit `/opt/middlewarehandler/server/config.json`: `domain` and `password` (your admin login).
If your MongoDB requires a login, set `mongoUri` to
`mongodb://USER:PASSWORD@127.0.0.1:27017/?authSource=middlewarehandler` with a user that has
`readWrite` on that database only. The app uses its own `middlewarehandler` database.
```
groupadd --system mhconfig
chgrp mhconfig /opt/middlewarehandler/server/config.json
chmod 640 /opt/middlewarehandler/server/config.json
cp /opt/middlewarehandler/deploy/middlewarehandler.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now middlewarehandler
systemctl status middlewarehandler
```

**Certificate** (a wildcard needs a DNS check; certbot shows two TXT records to add)
```
certbot certonly --manual --preferred-challenges dns --cert-name middlewarehandler \
  -d middleware.yourdomain.com -d '*.middleware.yourdomain.com'
```
A manual certificate does not renew itself: repeat this command before 90 days, then `systemctl reload nginx`.
If your DNS provider has a certbot plugin (for example Cloudflare), use it to renew automatically.
Do not use `certbot --nginx` for this; it edits Nginx files.

**Nginx** (adds one new file, edits no existing one)
```
sed 's/middleware\.yourdomain\.com/YOUR.DOMAIN/g' /opt/middlewarehandler/deploy/nginx.conf \
  > /etc/nginx/sites-available/zz-middlewarehandler.conf
ln -s /etc/nginx/sites-available/zz-middlewarehandler.conf /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
```
`reload` keeps the other sites running. If `nginx -t` fails, remove the link and nothing changes.
Without a `sites-enabled` folder, write the file to `/etc/nginx/conf.d/zz-middlewarehandler.conf`.
Do not open port 8765 in the firewall.

**Remove**
```
rm /etc/nginx/sites-enabled/zz-middlewarehandler.conf && nginx -t && systemctl reload nginx
systemctl disable --now middlewarehandler
```

## 3. Dashboard
Open `https://middleware.yourdomain.com`, sign in, add a gym, then a branch. Copy the branch key (shown once).

## 4. Each branch laptop (Windows)
Extract the zip, open `agent`, double-click `install.bat`. Enter the domain and that branch's key, Save, Start.
Each branch needs its own key. The domain and key are stored encrypted (Windows DPAPI) in `%ProgramData%\MiddlewareHandler\config.json`. `uninstall.bat` removes it.

## Inventory

Everything you buy is followed until it reaches a gym: purchases, stock, sales with a printable invoice,
part payments, returns, repairs, own-use tools, suppliers and reports. Money is in PKR.

1. Open **Sales** or **Reports** and set your business details once; they print on every invoice.
2. Add what you bought under **Purchases**. New items and suppliers can be typed in the same form.
3. Sell under **Sales**, then use **Print or save PDF** on the invoice.
4. On a branch page, the **Items** tab shows what was sold there and adds a sold reader to its records.

A purchase or invoice entered by mistake is deleted and entered again; this is refused once its pieces
were sold, returned or repaired. The Drive backup includes the inventory.

## Run locally
`pip install -r server/requirements.txt`, set `domain` to `localhost.test` and a password in `server/config.json`,
add `"insecureCookie": true`, then `python server/server.py`. The hosts `localhost.test` and each
`gym-branch-device.localhost.test` must point to `127.0.0.1` in your hosts file.

## Code layout (MVC)
```
server/app/            agent/app/
  models/       data: MongoDB on the server, config.json on the laptop
  views/        HTML templates and response shapes
  controllers/  one per area: auth, admin, tunnel, proxy / local panel
  services/     HTTP helpers, sessions, live tunnel connections, network
```
`server.py` and `agent.py` only start the app. `server/app/router.py` maps requests to controllers.

## Links
`https://middleware.yourdomain.com/gym/branch/device`, for example `/fitzone/gulshan/door`.
`?gym=fitzone&branch=gulshan&device=door` works too. A number (`/fitzone/gulshan/67`) opens the IP ending in .67.
Gym and branch ids are the name in lowercase without spaces.

## Notes
- Server data is in the `middlewarehandler` MongoDB database. Back it up with `mongodump --db middlewarehandler`.
- Device passwords and API keys are encrypted with `record.key` in `/var/lib/middlewarehandler/`. Back up that file
  too, and keep it apart from the database backup. Without it the saved passwords cannot be read.
- **Records** is the installation sheet: one row per device, linked to its gym and branch.
- **Import** (a button on Records) reads `.xlsx`, `.csv`, `.pdf` or pasted cells and shows a preview before saving. One row of column
  titles must include `Gym` and `ip`. PDF tables are best-effort, so check the preview.
- **Logs** is a viewer for the app logs. For each PC the last 7 days that have logs are kept; older days are removed.
- Each **branch** has its own page: devices, desktop app (open or closed, usage), backups, logs and settings. **Ctrl+K** finds any branch, device or page.
  Endpoints and the .NET class are in `client/dotnet`. Uploads are encrypted with `record.key`.
- **Setup files** has a **Middleware versions** tab (number, date, changes, file; the newest date is marked Latest)
  and an **Other files** tab. Files are stored in MongoDB, up to 500 MB each (`maxUploadMB` in `config.json`, and `client_max_body_size` in Nginx).
- Upgrading from the file-based version: an existing `registry.json` is imported once, when the database is empty.
  Branch keys keep working.
- Turn off laptop sleep and reserve device IPs in each branch router.

## Backups

A daily password-protected copy of everything can go to Google Drive: see [deploy/BACKUP.md](deploy/BACKUP.md).
