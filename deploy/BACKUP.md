# Daily backup to Google Drive

Every 24 hours one password-protected zip goes to your Google Drive: the whole database (records, gyms,
files, SQL backups, logs, templates, settings), `record.key`, `config.json`, and the nginx and systemd files.
The newest 7 are kept.

The commands use `/var/www/html/middlware`. Change it if the app is somewhere else.

## 1. Make your own Google client ID (once, on your PC)

rclone's shared Google client ID is being retired, so use your own. Follow
https://rclone.org/drive/#making-your-own-client-id and keep the client ID and secret.
A separate Google account used only for backups is safest.

## 2. Connect the VPS to Drive

```bash
apt install -y rclone
rclone config
```

Answer: `n` (new remote), name `gdrive`, type `drive`, your client ID and secret, scope `drive.file`
(rclone sees only the files it uploaded), and `n` to "Use auto config?". rclone then shows an
`rclone authorize ...` command. Run that on your PC (install rclone there too), sign in to Google,
and paste the result back on the VPS.

## 3. Choose the backup password

```bash
cd /var/www/html/middlware
git pull && venv/bin/pip install -r server/requirements.txt
printf '{"password": "CHANGE-ME", "remote": "gdrive:MiddlewareBackups", "keep": 7}\n' > /etc/middlewarehandler-backup.json
chmod 600 /etc/middlewarehandler-backup.json
nano /etc/middlewarehandler-backup.json     # put your own password, at least 12 characters
```

**Write this password down somewhere outside the VPS.** Without it the backups cannot be opened.

## 4. Turn it on

```bash
sed 's#/opt/middlewarehandler#/var/www/html/middlware#g' deploy/middleware-backup.service > /etc/systemd/system/middleware-backup.service
cp deploy/middleware-backup.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now middleware-backup.timer
systemctl start middleware-backup.service            # first backup now
journalctl -u middleware-backup -n 5 --no-pager      # should say "backup uploaded"
```

Look in Drive for the `MiddlewareBackups` folder. Check it now and then: nothing tells you if a backup fails.
Each copy is a full one, so 7 copies need 7 times the size of your data. A free account has 15 GB.

## Get everything back on a new VPS

1. Install the app as in the main README (Python, MongoDB, nginx, certificate).
2. Download the newest zip from Drive and copy it to the VPS.
3. Restore:

```bash
cd /var/www/html/middlware
systemctl stop middlewarehandler
venv/bin/python deploy/restore.py /root/middleware-YYYYMMDD-HHMMSS.zip     # add --replace if the app already ran
systemctl start middlewarehandler
```

Then point the domain to the new VPS. Branch keys and app keys keep working.

To only look inside a backup on Windows, open the zip with 7-Zip and type the password.
