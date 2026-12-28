# Desktop app client (.NET Framework 4.8)

1. Add `MiddlewareClient.cs` to your project and add a reference to **System.Net.Http**.
2. In the dashboard open **Apps**, press **App key** for the branch and copy it.
3. Use it in your main form:

```csharp
using MiddlewareHandler;

private MiddlewareClient client;

private void MainForm_Load(object sender, EventArgs e)
{
    // Read the key from your app's settings. Do not write it into the source code.
    // The version your installer set up. Use the program name shown under Windows "Installed apps".
    string version = MiddlewareClient.InstalledVersion("Your App Name") ?? Application.ProductVersion;
    client = new MiddlewareClient("https://middleware.engrabdulhadi.dev/", Properties.Settings.Default.AppKey, version);
    client.Start();
}

private void MainForm_FormClosing(object sender, FormClosingEventArgs e)
{
    client.Stop();
}

private async void btnBackup_Click(object sender, EventArgs e)
{
    bool sent = await client.SendBackupAsync(@"Server=.\SQLEXPRESS;Database=master;Integrated Security=true", "YourDatabase", @"C:\MiddlewareBackups");
    MessageBox.Show(sent ? "Backup sent." : "Saved. It will be sent later: " + client.LastError);
}

// after an error, or once a day
await client.SendLogAsync(@"C:\YourApp\logs\app.log");
```

- The backup is made with `NO_COMPRESSION` so the server's database viewer can read it; the client gzips it before sending.
- The SQL login needs permission to back up the database (`db_backupoperator`).
- The SQL Server service must be able to write to the backup folder. If you get "Access is denied",
  give `NT Service\MSSQL$SQLEXPRESS` modify rights on it.
- Files that cannot be sent wait in `%LocalAppData%\MiddlewareHandlerOutbox` and go out with a later ping.

The **Apps** page compares this version with the newest one under **Setup files → Middleware versions**,
so enter the same numbers there as in your installer.

## Endpoints

All need `Authorization: Bearer <app key>`.

| Request | Body |
|---|---|
| `POST /api/v1/ping` | `{"pc": "...", "version": "...", "event": "opened", "running" or "closed", "utcOffset": 300}` |
| `POST /api/v1/backups?name=db.bak.gz&pc=PC1` | the file |
| `POST /api/v1/logs?name=app.log.gz&pc=PC1` | the file |
| `POST /api/v1/email` | `{"to": "...", "subject": "...", "html": "..."}` |

The server keeps the newest 14 backups per PC and deletes logs after 7 days.
