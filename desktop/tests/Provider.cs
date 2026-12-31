// Temporary Windows test CLI for the relocated release. Never bundled in Spur.
// A sign-in writes a marker *only* inside the test profile. No network or credentials.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

class Provider {
    static int Main(string[] args) {
        var env = new Func<string, string>(Environment.GetEnvironmentVariable);
        var user = env("USERPROFILE");
        if (String.IsNullOrEmpty(user) || !File.Exists(Path.Combine(user, "spur-test-profile"))) return 2;
        bool codex = Path.GetFileNameWithoutExtension(Environment.GetCommandLineArgs()[0]) == "codex";
        var home = codex ? Path.Combine(user, "SpurV2", "codex-profile") : user;
        var signedIn = Path.Combine(home, "test-login");
        if (args[0] == "--version") { Console.WriteLine("test-cli"); return 0; }
        if (Array.IndexOf(args, "login") != -1) {
            if (args.Length == 2) return File.Exists(signedIn) ? 0 : 1;
            if (codex && (env("CODEX_HOME") != home || args.Length != 3 ||
                          args[0] != "-c" || args[1] != "cli_auth_credentials_store=\"file\"")) return 3;
            if (!codex && (env("CODEX_HOME") != null || args.Length != 1)) return 4;
            if (File.Exists(Path.Combine(user, "hold"))) {
                File.WriteAllText(Path.Combine(user, "waiting"), "waiting");
                System.Threading.Thread.Sleep(20000);
                return 1;
            }
            File.AppendAllText(signedIn, "ok");
            return 0;
        }
        if (codex && (args[0] != "app-server" || env("CODEX_HOME") != home)) return 5;
        if (!codex && (args[0] != "acp" || !File.Exists(signedIn))) return 6;
        var json = new JavaScriptSerializer();
        Console.OutputEncoding = new UTF8Encoding(false);
        string line;
        while ((line = Console.ReadLine()) != null) {
            var msg = json.Deserialize<Dictionary<string, object>>(line);
            if (!msg.ContainsKey("id")) continue;
            object value;
            switch ((string)msg["method"]) {
                case "initialize":
                    value = new { codexHome = home, protocolVersion = 1 };
                    break;
                case "account/read":
                    value = new { account = File.Exists(signedIn) ? new { type = "chatgpt", email = "fixture@example.org" } : null };
                    break;
                case "model/list":
                    value = new { data = new[] { new { id = "account-codex", isDefault = true } } };
                    break;
                case "command/exec":
                    Console.WriteLine(json.Serialize(new { id = msg["id"], error = new { message = "no sandbox" } }));
                    continue;
                case "session/new":
                case "session/set_config_option":
                    string model = "account-agy";
                    if ((string)msg["method"] == "session/new") {
                        var folder = args[Array.IndexOf(args, "--gemini-dir") + 1];
                        var dir = Directory.CreateDirectory(Path.Combine(folder, "antigravity-cli", "conversations"));
                        File.WriteAllText(Path.Combine(dir.FullName, "probe.db"), "test");
                    } else {
                        // Only the throwaway connection probe can inspect per-model effort levels.
                        var settings = (Dictionary<string, object>)msg["params"];
                        model = (string)settings["value"];
                        if (codex || (string)settings["sessionId"] != "probe" ||
                            (string)settings["configId"] != "model" ||
                            (model != "other" && model != "account-agy")) goto default;
                    }
                    value = new { sessionId = "probe", configOptions = new object[] {
                        new { id = "mode", currentValue = "default" },
                        new { id = "model", currentValue = model, options = new[] {
                            new { value = "other" }, new { value = "account-agy" } } }
                    }};
                    break;
                default:
                    File.WriteAllText(Path.Combine(user, "unexpected-request"), (string)msg["method"]);
                    return 7;
            }
            Console.WriteLine(json.Serialize(new { jsonrpc = "2.0", id = msg["id"], result = value }));
        }
        return 0;
    }
}
