// MiddlewareHandler client for .NET Framework 4.8 (also compiles with the C# 5 compiler).
// Add a reference to System.Net.Http. See README.md in this folder.
using System;
using System.Data.SqlClient;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32;

namespace MiddlewareHandler
{
    /// <summary>
    /// Tells the server the app is open, and sends SQL backups and log files.
    /// Files that cannot be sent (no internet) wait in the outbox folder and are sent later.
    /// </summary>
    public sealed class MiddlewareClient : IDisposable
    {
        private readonly HttpClient http;
        private readonly string version;
        private readonly string outbox;
        private readonly SemaphoreSlim sending = new SemaphoreSlim(1, 1);
        private Timer timer;

        /// <summary>The last problem, for your own log. Nothing here ever throws into your app from the timer.</summary>
        public string LastError { get; private set; }

        public MiddlewareClient(string serverUrl, string appKey, string appVersion)
        {
            ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
            http = new HttpClient { BaseAddress = new Uri(serverUrl), Timeout = TimeSpan.FromMinutes(30) };
            http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", appKey);
            version = appVersion;
            outbox = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MiddlewareHandlerOutbox");
            Directory.CreateDirectory(outbox);
        }

        /// <summary>
        /// The version your installer registered in Windows (the one shown under Installed apps), or null.
        /// Pass the program's name exactly as it appears there.
        /// </summary>
        public static string InstalledVersion(string programName)
        {
            foreach (RegistryHive hive in new[] { RegistryHive.LocalMachine, RegistryHive.CurrentUser })
                foreach (RegistryView view in new[] { RegistryView.Registry64, RegistryView.Registry32 })
                    using (RegistryKey root = RegistryKey.OpenBaseKey(hive, view))
                    using (RegistryKey list = root.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"))
                    {
                        if (list == null) continue;
                        foreach (string id in list.GetSubKeyNames())
                            using (RegistryKey entry = list.OpenSubKey(id))
                            {
                                if (entry == null) continue;
                                string name = entry.GetValue("DisplayName") as string;
                                string found = entry.GetValue("DisplayVersion") as string;
                                // Some installers put the version in the name too: "My App version 2.1".
                                if (name != null && found != null && (name.Equals(programName, StringComparison.OrdinalIgnoreCase)
                                        || name.StartsWith(programName + " ", StringComparison.OrdinalIgnoreCase)))
                                    return found;
                            }
                    }
            return null;
        }

        /// <summary>Call when the app opens. Pings every minute until Stop.</summary>
        public void Start()
        {
            Task.Run(() => PingAsync("opened"));
            timer = new Timer(delegate
            {
                PingAsync("running").Wait();
                SendPendingAsync().Wait();
            }, null, TimeSpan.FromMinutes(1), TimeSpan.FromMinutes(1));
        }

        /// <summary>Call when the app closes. Waits a few seconds at most.</summary>
        public void Stop()
        {
            if (timer != null) { timer.Dispose(); timer = null; }
            Task.Run(() => PingAsync("closed")).Wait(TimeSpan.FromSeconds(4));
        }

        public async Task<bool> PingAsync(string state)
        {
            try
            {
                string json = "{\"pc\":" + Quote(Environment.MachineName) + ",\"version\":" + Quote(version)
                    + ",\"event\":" + Quote(state) + ",\"utcOffset\":"
                    + ((int)TimeZoneInfo.Local.GetUtcOffset(DateTime.Now).TotalMinutes).ToString(CultureInfo.InvariantCulture) + "}";
                using (var content = new StringContent(json, Encoding.UTF8, "application/json"))
                using (var response = await http.PostAsync("api/v1/ping", content).ConfigureAwait(false))
                {
                    if (!response.IsSuccessStatusCode) LastError = "Ping refused: " + (int)response.StatusCode;
                    return response.IsSuccessStatusCode;
                }
            }
            catch (Exception e) { LastError = e.Message; return false; }
        }

        /// <summary>
        /// Backs up a SQL Server database, compresses it and sends it.
        /// workFolder must be on the SQL Server's computer and writable by the SQL Server service.
        /// </summary>
        public async Task<bool> SendBackupAsync(string connectionString, string database, string workFolder)
        {
            Directory.CreateDirectory(workFolder);
            string stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture);
            string bak = Path.Combine(workFolder, database + "-" + stamp + ".bak");
            try
            {
                using (var connection = new SqlConnection(connectionString))
                {
                    await connection.OpenAsync().ConfigureAwait(false);
                    // COPY_ONLY leaves your own backup plan untouched. NO_COMPRESSION keeps the file readable by the
                    // server's database viewer; it is gzipped before sending anyway.
                    string sql = "BACKUP DATABASE [" + database.Replace("]", "]]") + "] TO DISK = @file WITH INIT, COPY_ONLY, NO_COMPRESSION";
                    using (var command = new SqlCommand(sql, connection))
                    {
                        command.CommandTimeout = 1800;
                        command.Parameters.AddWithValue("@file", bak);
                        await command.ExecuteNonQueryAsync().ConfigureAwait(false);
                    }
                }
                Queue("backups", bak);
            }
            finally
            {
                if (File.Exists(bak)) File.Delete(bak);
            }
            return await SendPendingAsync().ConfigureAwait(false);
        }

        /// <summary>Compresses a log file and sends it. The log may still be open for writing.</summary>
        public async Task<bool> SendLogAsync(string logFile)
        {
            Queue("logs", logFile);
            return await SendPendingAsync().ConfigureAwait(false);
        }

        /// <summary>
        /// Sends an email through the server. Returns false and sets LastError if it could not be sent.
        /// It is not retried, so you never send one twice without knowing.
        /// </summary>
        public async Task<bool> SendEmailAsync(string to, string subject, string html)
        {
            try
            {
                string json = "{\"to\":" + Quote(to) + ",\"subject\":" + Quote(subject) + ",\"html\":" + Quote(html) + "}";
                using (var content = new StringContent(json, Encoding.UTF8, "application/json"))
                using (var response = await http.PostAsync("api/v1/email", content).ConfigureAwait(false))
                {
                    if (response.IsSuccessStatusCode) return true;
                    LastError = "Email refused: " + await response.Content.ReadAsStringAsync().ConfigureAwait(false);
                    return false;
                }
            }
            catch (Exception e) { LastError = e.Message; return false; }
        }

        /// <summary>Sends everything waiting in the outbox. True when nothing is left.</summary>
        public async Task<bool> SendPendingAsync()
        {
            if (!await sending.WaitAsync(0).ConfigureAwait(false)) return false;
            try
            {
                foreach (string endpoint in new[] { "backups", "logs" })
                {
                    string folder = Path.Combine(outbox, endpoint);
                    if (!Directory.Exists(folder)) continue;
                    foreach (string file in Directory.GetFiles(folder, "*.gz"))
                    {
                        string url = "api/v1/" + endpoint + "?name=" + Uri.EscapeDataString(Path.GetFileName(file))
                            + "&pc=" + Uri.EscapeDataString(Environment.MachineName);
                        using (var stream = File.OpenRead(file))
                        using (var content = new StreamContent(stream))
                        using (var response = await http.PostAsync(url, content).ConfigureAwait(false))
                        {
                            if (!response.IsSuccessStatusCode)
                            {
                                LastError = "Upload refused: " + (int)response.StatusCode;
                                return false;
                            }
                        }
                        File.Delete(file);
                    }
                }
                return true;
            }
            catch (Exception e) { LastError = e.Message; return false; }
            finally { sending.Release(); }
        }

        private void Queue(string endpoint, string source)
        {
            string folder = Path.Combine(outbox, endpoint);
            Directory.CreateDirectory(folder);
            string name = Path.GetFileName(source);
            if (endpoint == "logs") name = DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture) + "-" + name;
            string target = Path.Combine(folder, name + ".gz");
            using (var input = new FileStream(source, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            using (var output = File.Create(target + ".part"))
            using (var zip = new GZipStream(output, CompressionMode.Compress))
                input.CopyTo(zip);
            if (File.Exists(target)) File.Delete(target);
            File.Move(target + ".part", target);
        }

        private static string Quote(string text)
        {
            var result = new StringBuilder("\"");
            foreach (char c in text ?? "")
            {
                if (c == '"' || c == '\\') result.Append('\\').Append(c);
                else if (c < ' ') result.Append("\\u").Append(((int)c).ToString("x4"));
                else result.Append(c);
            }
            return result.Append('"').ToString();
        }

        public void Dispose()
        {
            if (timer != null) timer.Dispose();
            http.Dispose();
        }
    }
}
