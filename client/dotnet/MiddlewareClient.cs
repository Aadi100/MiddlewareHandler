// MiddlewareHandler client for .NET Framework 4.8 (also compiles with the C# 5 compiler).
// Add references to System.Net.Http and System.Security. See README.md in this folder.
using System;
using System.Collections.Generic;
using System.Data.SqlClient;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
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
        private readonly string appKey;
        private readonly SemaphoreSlim signing = new SemaphoreSlim(1, 1);
        private string token;
        private DateTime tokenUntil;
        private readonly string version;
        private readonly string outbox;
        private readonly SemaphoreSlim sending = new SemaphoreSlim(1, 1);
        private Timer timer;

        /// <summary>The last problem, for your own log. Nothing here ever throws into your app from the timer.</summary>
        public string LastError { get; private set; }

        public MiddlewareClient(string serverUrl, string appKey, string appVersion)
        {
            this.appKey = appKey;
            ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
            var server = new Uri(serverUrl);
            // Over plain http anyone on the network could read the key. Only this computer itself is allowed, for testing.
            if (server.Scheme != Uri.UriSchemeHttps && !server.IsLoopback)
                throw new ArgumentException("The server address must start with https://", "serverUrl");
            // Redirects are not followed, so the key and the files only go to the address given here.
            http = new HttpClient(new HttpClientHandler { AllowAutoRedirect = false }) { BaseAddress = server, Timeout = TimeSpan.FromMinutes(30) };
            version = appVersion;
            outbox = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MiddlewareHandlerOutbox");
            Directory.CreateDirectory(outbox);
        }

        private static readonly byte[] KeyPurpose = Encoding.UTF8.GetBytes("MiddlewareHandler app key");

        private static string KeyFile(string file)
        {
            return file ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MiddlewareHandler", "app.key");
        }

        /// <summary>
        /// Stores the app key encrypted by Windows (DPAPI) for this Windows user. A copy of the file
        /// is useless on another computer or account. Call once, when the key is first typed in.
        /// </summary>
        public static void SaveKey(string appKey, string file = null)
        {
            string path = KeyFile(file);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.WriteAllBytes(path, ProtectedData.Protect(Encoding.UTF8.GetBytes(appKey.Trim()), KeyPurpose, DataProtectionScope.CurrentUser));
        }

        /// <summary>The saved app key, or null if none is saved for this Windows user.</summary>
        public static string LoadKey(string file = null)
        {
            try { return Encoding.UTF8.GetString(ProtectedData.Unprotect(File.ReadAllBytes(KeyFile(file)), KeyPurpose, DataProtectionScope.CurrentUser)); }
            catch (IOException) { return null; }
            catch (CryptographicException) { return null; }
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

        // The app key goes only to api/v1/token. Everything else carries the token it returns, which lasts an hour.
        private async Task<string> TokenAsync()
        {
            await signing.WaitAsync().ConfigureAwait(false);
            try
            {
                if (token != null && DateTime.UtcNow < tokenUntil) return token;
                using (var request = new HttpRequestMessage(HttpMethod.Post, "api/v1/token") { Content = new StringContent("") })
                {
                    request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", appKey);
                    using (var response = await http.SendAsync(request).ConfigureAwait(false))
                    {
                        if (!response.IsSuccessStatusCode) throw new InvalidOperationException(await Refusal("Sign in", response).ConfigureAwait(false));
                        string json = await response.Content.ReadAsStringAsync().ConfigureAwait(false);
                        token = Regex.Match(json, "\"token\"\\s*:\\s*\"([^\"]+)\"").Groups[1].Value;
                        int seconds = int.Parse(Regex.Match(json, "\"expiresIn\"\\s*:\\s*(\\d+)").Groups[1].Value, CultureInfo.InvariantCulture);
                        tokenUntil = DateTime.UtcNow.AddSeconds(seconds - 300);     // renewed a little early
                        return token;
                    }
                }
            }
            finally { signing.Release(); }
        }

        // "Ping refused (401): Missing, wrong or expired token." from the server's error body.
        private static async Task<string> Refusal(string what, HttpResponseMessage response)
        {
            string body = await response.Content.ReadAsStringAsync().ConfigureAwait(false);
            Match message = Regex.Match(body, "\"message\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
            return what + " refused (" + (int)response.StatusCode + ")" + (message.Success ? ": " + Regex.Unescape(message.Groups[1].Value) : "");
        }

        private async Task<HttpResponseMessage> PostAsync(string url, HttpContent content)
        {
            string current = await TokenAsync().ConfigureAwait(false);
            var request = new HttpRequestMessage(HttpMethod.Post, url) { Content = content };
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", current);
            HttpResponseMessage response = await http.SendAsync(request).ConfigureAwait(false);
            if (response.StatusCode == HttpStatusCode.Unauthorized) token = null;       // sign in again next time
            return response;
        }

        public async Task<bool> PingAsync(string state)
        {
            try
            {
                string json = "{\"pc\":" + Quote(Environment.MachineName) + ",\"version\":" + Quote(version)
                    + ",\"event\":" + Quote(state) + ",\"utcOffset\":"
                    + ((int)TimeZoneInfo.Local.GetUtcOffset(DateTime.Now).TotalMinutes).ToString(CultureInfo.InvariantCulture) + "}";
                using (var content = new StringContent(json, Encoding.UTF8, "application/json"))
                using (var response = await PostAsync("api/v1/ping", content).ConfigureAwait(false))
                {
                    if (!response.IsSuccessStatusCode) LastError = await Refusal("Ping", response).ConfigureAwait(false);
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
                    // COPY_ONLY leaves your own backup plan untouched.
                    string sql = "BACKUP DATABASE [" + database.Replace("]", "]]") + "] TO DISK = @file WITH INIT, COPY_ONLY";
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
            return await SendLogsAsync(new[] { logFile }).ConfigureAwait(false);
        }

        /// <summary>
        /// Sends several log files, for example Directory.GetFiles(folder, "*.log"). A file that cannot be
        /// read is skipped and reported in LastError. True when every file was sent.
        /// </summary>
        public async Task<bool> SendLogsAsync(IEnumerable<string> logFiles)
        {
            string skipped = null;
            foreach (string file in logFiles)
            {
                try { Queue("logs", file); }
                catch (IOException e) { skipped = e.Message; }
                catch (UnauthorizedAccessException e) { skipped = e.Message; }
            }
            bool sent = await SendPendingAsync().ConfigureAwait(false);
            if (skipped != null) LastError = skipped;
            return sent && skipped == null;
        }

        /// <summary>
        /// Sends one of the email templates made on the server, with a value for each of its fields.
        /// Returns false and sets LastError if it could not be sent.
        /// It is not retried, so you never send one twice without knowing.
        /// </summary>
        public async Task<bool> SendEmailAsync(string to, string template, IDictionary<string, string> data = null)
        {
            try
            {
                var values = new StringBuilder();
                if (data != null)
                    foreach (var pair in data)
                        values.Append(values.Length == 0 ? "" : ",").Append(Quote(pair.Key)).Append(':').Append(Quote(pair.Value));
                string json = "{\"to\":" + Quote(to) + ",\"template\":" + Quote(template) + ",\"data\":{" + values + "}}";
                using (var content = new StringContent(json, Encoding.UTF8, "application/json"))
                using (var response = await PostAsync("api/v1/email", content).ConfigureAwait(false))
                {
                    if (response.IsSuccessStatusCode) return true;
                    LastError = await Refusal("Email", response).ConfigureAwait(false);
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
                        // The log's own date, which decides how long the server keeps it.
                        if (endpoint == "logs")
                            url += "&date=" + ((long)(File.GetLastWriteTimeUtc(file) - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds).ToString(CultureInfo.InvariantCulture);
                        using (var stream = File.OpenRead(file))
                        using (var content = new StreamContent(stream))
                        using (var response = await PostAsync(url, content).ConfigureAwait(false))
                        {
                            if (!response.IsSuccessStatusCode)
                            {
                                LastError = await Refusal("Upload", response).ConfigureAwait(false);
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
            // Two logs with the same name, from different folders, must not replace each other.
            for (int i = 2; endpoint == "logs" && File.Exists(target); i++)
                target = Path.Combine(folder, i.ToString(CultureInfo.InvariantCulture) + "-" + name + ".gz");
            using (var input = new FileStream(source, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            using (var output = File.Create(target + ".part"))
            using (var zip = new GZipStream(output, CompressionMode.Compress))
                input.CopyTo(zip);
            if (File.Exists(target)) File.Delete(target);
            File.Move(target + ".part", target);
            if (endpoint == "logs") File.SetLastWriteTimeUtc(target, File.GetLastWriteTimeUtc(source));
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
