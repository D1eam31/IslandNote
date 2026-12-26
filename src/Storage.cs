using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Xml;

namespace IslandNote
{
    [DataContract]
    public class Note
    {
        [DataMember] public string Title = "";
        [DataMember(IsRequired = true)] public string Body = "";
        [DataMember] public double Offset;
    }

    [DataContract]
    public class Notebook
    {
        [DataMember(IsRequired = true)] public List<Note> Notes = new List<Note> { new Note() };
        [DataMember] public int Selected;
        [DataMember] public double Position = 0.5;

        [OnDeserializing]
        private void SetDefaults(StreamingContext context)
        {
            // DataContractJsonSerializer skips the field initializers.
            Position = 0.5;
        }
    }

    // The single UI instance owns this store. Never open the live file for writing.
    internal sealed class Storage
    {
        private readonly string folder, path, backup;
        private readonly DataContractJsonSerializer json = new DataContractJsonSerializer(typeof(Notebook));
        private readonly DataContractJsonSerializer settingsJson = new DataContractJsonSerializer(typeof(DisplaySettings));
        private bool loadFailed;

        public string RecoveryPath { get; private set; }

        public Storage(string folder)
        {
            this.folder = Path.GetFullPath(folder);
            path = Path.Combine(this.folder, "notes.json");
            backup = path + ".bak";
        }

        public Notebook Load()
        {
            loadFailed = true;
            RecoveryPath = null;
            Directory.CreateDirectory(folder);
            Notebook result;
            try
            {
                result = Read(path);
            }
            catch (FileNotFoundException)
            {
                // An interrupted replacement can leave only the previous version.
                if (File.Exists(backup))
                {
                    result = Read(backup);
                    RecoveryPath = backup;
                }
                else result = new Notebook();
            }
            catch (InvalidDataException error)
            {
                if (!File.Exists(backup))
                    throw new InvalidDataException("便签文件损坏，原文件已保留：" + path, error);
                // Read and validate the backup *before* relocating the bad file.
                result = Read(backup);
                string broken = path + ".corrupt-" + Guid.NewGuid().ToString("N");
                File.Move(path, broken);
                RecoveryPath = broken;
            }
            loadFailed = false;
            return result;
        }

        private Notebook Read(string file)
        {
            using (FileStream stream = File.OpenRead(file))
            {
                Notebook book;
                try { book = (Notebook)json.ReadObject(stream); }
                catch (SerializationException e) { throw new InvalidDataException("无法解析便签文件：" + file, e); }
                catch (XmlException e) { throw new InvalidDataException("无法解析便签文件：" + file, e); }
                Normalize(book);
                return book;
            }
        }

        private static void Normalize(Notebook book)
        {
            if (book == null || book.Notes == null || book.Notes.Count == 0)
                throw new InvalidDataException("便签列表无效。");
            foreach (Note note in book.Notes)
            {
                if (note == null || note.Body == null)
                    throw new InvalidDataException("便签内容无效。");
                if (note.Title == null) note.Title = "";
                if (!(note.Offset >= 0) || Double.IsInfinity(note.Offset)) note.Offset = 0;
            }
            if (book.Selected < 0 || book.Selected >= book.Notes.Count) book.Selected = 0;
            if (!(book.Position >= 0 && book.Position <= 1)) book.Position = 0.5;
        }

        public void Save(Notebook book)
        {
            if (loadFailed) throw new InvalidOperationException("读取便签失败，已阻止覆盖原文件。");
            Normalize(book);
            WriteFile(path, backup, json, book);
        }

        public DisplaySettings LoadSettings(double legacyPosition)
        {
            try
            {
                using (var stream = File.OpenRead(Path.Combine(folder, "settings.json")))
                {
                    var settings = (DisplaySettings)settingsJson.ReadObject(stream);
                    if (settings != null) return settings.Normalized();
                }
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            catch (SerializationException) { }
            catch (XmlException) { }
            return new DisplaySettings { Position = legacyPosition * 100 };
        }

        public void SaveSettings(DisplaySettings settings)
        {
            WriteFile(Path.Combine(folder, "settings.json"), null, settingsJson, settings.Normalized());
        }

        private void WriteFile(string destination, string prior, DataContractJsonSerializer serializer, object value)
        {
            Directory.CreateDirectory(folder);
            string temp = destination + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                using (FileStream stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    serializer.WriteObject(stream, value);
                    stream.Flush(true);
                }
                if (File.Exists(destination)) File.Replace(temp, destination, prior);
                else File.Move(temp, destination);
            }
            finally
            {
                if (File.Exists(temp)) File.Delete(temp);
            }
        }
    }
}
