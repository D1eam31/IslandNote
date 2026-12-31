using System;
using System.IO;

namespace IslandNote
{
    internal static class StorageTests
    {
        private static void Check(bool condition, string reason)
        {
            if (!condition) throw new Exception("Storage: " + reason);
        }

        public static void Run()
        {
            string folder = Path.GetFullPath(Path.Combine("work", "test-notes-" + Guid.NewGuid().ToString("N")));
            Directory.CreateDirectory(folder);
            try
            {
                string main = Path.Combine(folder, "notes.json");
                string backup = main + ".bak";
                var store = new Storage(folder);
                var book = store.Load();
                Check(book.Notes.Count == 1 && book.Notes[0].Body == "" &&
                    book.Notes[0].Title == "" && book.Position == .5, "empty defaults");
                File.WriteAllText(main, "{\"Notes\":[{\"Body\":\"first\"},{\"Body\":\"second\"}],\"Selected\":1}");
                var legacy = store.Load();
                Check(legacy.Notes[0].Category == "" && legacy.Notes[0].Tags.Length == 0, "old notes have no labels");
                Check(String.Join("/", Note.ParseTags(" ，工作, WIP、wip ;Urgent； 工作， ;")) == "工作/WIP/Urgent",
                    "split, trim and deduplicate labels");
                Check(!legacy.Notes[0].Pinned && !legacy.Notes[1].Pinned && legacy.Selected == 1, "old notes keep order without pin flags");
                legacy.Notes[1].Pinned = true;
                store.Save(legacy);
                legacy = store.Load();
                Check(legacy.Notes[0].Body == "second" && legacy.Selected == 0 && legacy.Notes[0].Pinned, "repair mixed groups without losing current note");

                string config = Path.Combine(folder, "settings.json");
                File.WriteAllText(config, "{\"position\":28.5,\"width\":520,\"height\":380,\"hover_ms\":650}");
                var settings = store.LoadSettings(.5);
                Check(settings.Hotkey == "Alt+V", "legacy shortcut default");
                foreach (string key in new[] { "Alt+V", "Ctrl+Alt+V", "off" })
                {
                    store.SaveSettings(new DisplaySettings { Hotkey = key });
                    Check(store.LoadSettings(.5).Hotkey == key, "persist shortcut");
                }
                Check(new DisplaySettings { Hotkey = "unknown" }.Normalized().Hotkey == "off", "unknown shortcut stays disabled");
                Check(settings.Position == 28.5 && settings.Width == 520 && settings.Height == 380 &&
                    settings.HoverMs == 650 && settings.FontSize == 15 && settings.LineGap == 6 &&
                    settings.Transparency == 0 && settings.Blur == 55 && settings.LeaveMs == 300 && settings.Edge == "top", "pre-upgrade display settings");
                Check(new DisplaySettings { Blur = -1 }.Normalized().Blur == 0 &&
                    new DisplaySettings { Blur = 101 }.Normalized().Blur == 100, "blur limits");
                store.SaveSettings(new DisplaySettings { Blur = 0 });
                Check(store.LoadSettings(.5).Blur == 0, "explicit blur off");
                Check(new DisplaySettings { Edge = "unknown" }.Normalized().Edge == "top", "invalid edge");
                store.SaveSettings(new DisplaySettings { Edge = "right", FontSize = 100, LineGap = 0, Transparency = 90, LeaveMs = 0 });
                settings = store.LoadSettings(.5);
                Check(settings.FontSize == 32 && settings.LineGap == 0 && settings.Transparency == 85 &&
                    settings.LeaveMs == 0 && settings.Edge == "right", "display limits and explicit zeros");
                settings = new DisplaySettings { FontSize = 0, LineGap = 100, Transparency = -1, LeaveMs = 9000 }.Normalized();
                Check(settings.FontSize == 11 && settings.LineGap == 24 && settings.Transparency == 0 &&
                    settings.LeaveMs == 5000, "other display limits");

                string body = "微信 👋\r\n\0\u001f\"\\\t" + new string('字', 200000);
                book.Notes[0].Body = body;
                book.Notes.Add(new Note { Title = "网页", Body = "https://example.org", Offset = 42.5 });
                book.Selected = 1;
                book.Position = .875;
                store.Save(book);
                book = new Storage(folder).Load();
                Check(book.Selected == 1 && book.Position == .875 && book.Notes.Count == 2, "selection");
                Check(book.Notes[0].Body == body && book.Notes[1].Title == "网页" &&
                    book.Notes[1].Offset == 42.5, "text and offset round trip");

                book.Notes[0].Body = "previous";
                store.Save(book);
                book.Notes[0].Body = "current";
                store.Save(book);
                Check(store.Load().Notes[0].Body == "current", "latest revision");
                File.WriteAllText(main, "{");
                book = store.Load();
                Check(book.Notes[0].Body == "previous", "restore previous revision");
                Check(File.ReadAllText(store.RecoveryPath) == "{", "keep corrupted original");
                Check(new Storage(folder).Load().Notes[0].Body == "previous", "backup-only restart");
                store.Save(book);
                Check(File.Exists(main) && File.Exists(backup), "safe post-recovery save");

                File.WriteAllText(main, "{\"Notes\":[]}");
                File.WriteAllText(backup, "{}");
                try { store.Load(); throw new Exception("Accepted two invalid files"); }
                catch (InvalidDataException) { }
                try { store.Save(book); throw new Exception("Saved after failed load"); }
                catch (InvalidOperationException) { }
                Check(File.ReadAllText(main) == "{\"Notes\":[]}" && File.ReadAllText(backup) == "{}",
                    "keep both invalid files untouched");
                Check(Directory.GetFiles(folder, "*.tmp").Length == 0, "no abandoned writes");
            }
            finally
            {
                foreach (string file in Directory.GetFiles(folder)) File.Delete(file);
                Directory.Delete(folder);
            }
        }
    }
}
