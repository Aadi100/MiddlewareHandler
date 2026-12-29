# Desktop app client (.NET Framework 4.8)

1. Add `MiddlewareClient.cs` to your project and add references to **System.Net.Http** and **System.Security**.
2. In the dashboard open the branch, then **Desktop app**, press **New app key** and copy it.
3. Use it in your main form:

```csharp
using MiddlewareHandler;

private MiddlewareClient client;

private void MainForm_Load(object sender, EventArgs e)
{
    // Once, when the key is typed into your app:  MiddlewareClient.SaveKey(textBoxKey.Text);
    // It is stored encrypted for this Windows user. Do not keep it in settings or source code.
    // The version your installer set up. Use the program name shown under Windows "Installed apps".
    string version = MiddlewareClient.InstalledVersion("Your App Name") ?? Application.ProductVersion;
    client = new MiddlewareClient("https://middleware.engrabdulhadi.dev/", MiddlewareClient.LoadKey(), version);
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

- The SQL login needs permission to back up the database (`db_backupoperator`).
- The SQL Server service must be able to write to the backup folder. If you get "Access is denied",
  give `NT Service\MSSQL$SQLEXPRESS` modify rights on it.
- Files that cannot be sent wait in `%LocalAppData%\MiddlewareHandlerOutbox` and go out with a later ping.

The dashboard compares this version with the newest one under **Setup files → Middleware versions**,
so enter the same numbers there as in your installer.

## Endpoints

`POST /api/v1/token` with `Authorization: Bearer <app key>` returns a JWT that lasts an hour; all other requests
send `Authorization: Bearer <token>`. Times are epoch seconds. The C# class does this for you.

Every answer is JSON: `{"success": true, "data": {...}, "time": 1798621200}`, or on failure
`{"success": false, "error": {"code": "unauthorized", "message": "..."}, "time": 1798621200}`.

| Request | Body |
|---|---|
| `POST /api/v1/ping` | `{"pc": "...", "version": "...", "event": "opened", "running" or "closed", "utcOffset": 300}` |
| `POST /api/v1/backups?name=db.bak.gz&pc=PC1` | the file |
| `POST /api/v1/logs?name=app.log.gz&pc=PC1` | the file |
| `POST /api/v1/templates` | empty; lists the email templates and their fields |
| `POST /api/v1/email` | `{"to": "...", "template": "fee-reminder", "data": {"name": "Ali"}}` |

The server keeps the newest 14 backups per PC and for logs, the last 7 days that have any.

Email can only use a template made on the dashboard (**Email, Templates**):

```csharp
await client.SendEmailAsync("member@example.com", "fee-reminder", new Dictionary<string, string>
{
    { "name", "Ali" }, { "amount", "5000" }, { "date", "5 January" }
});
```

Several log files can be sent at once:

```csharp
await client.SendLogsAsync(Directory.GetFiles(@"C:\YourApp\logs", "*.log"));
```
