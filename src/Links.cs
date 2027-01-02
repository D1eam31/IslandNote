using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text.RegularExpressions;

namespace IslandNote
{
    internal sealed class WebLink
    {
        public readonly int Start;
        public readonly int Length;
        public readonly Uri Target;

        public WebLink(int start, int length, Uri target)
        {
            Start = start;
            Length = length;
            Target = target;
        }
    }

    internal static class Links
    {
        // Avoid matching the middle of an email, a host name or another protocol's path.
        private static readonly Regex Prefix = new Regex(
            @"(?<![a-z0-9._@+/%\\-])(?:https?://|www\.)",
            RegexOptions.CultureInvariant | RegexOptions.IgnoreCase);

        private const string Separators = "<>\"'\u0060\\，。！？、；：‘’“”《》〈〉（）【】「」『』…—";

        // Preserve offsets in the unmodified note, even when www. needs a scheme.
        public static IEnumerable<WebLink> Find(string text)
        {
            if (String.IsNullOrEmpty(text)) yield break;
            int cursor = 0;
            while (cursor < text.Length)
            {
                Match prefix = Prefix.Match(text, cursor);
                if (!prefix.Success) yield break;
                int start = prefix.Index;
                cursor = start + prefix.Length;
                int round = 0, square = 0, curly = 0;
                while (cursor < text.Length)
                {
                    char c = text[cursor];
                    if (Char.IsWhiteSpace(c) || Char.IsControl(c) ||
                        Char.GetUnicodeCategory(c) == UnicodeCategory.Format || Separators.IndexOf(c) >= 0)
                        break;
                    // Keep balanced parentheses, e.g. in Wikipedia links, without
                    // swallowing a surrounding Markdown or sentence delimiter.
                    if (c == '(') round++;
                    if (c == '[') square++;
                    if (c == '{') curly++;
                    if ((c == ')' && --round < 0) || (c == ']' && --square < 0) ||
                        (c == '}' && --curly < 0)) break;
                    cursor++;
                }

                int end = cursor;
                while (end > start && ".,!?;:".IndexOf(text[end - 1]) >= 0) end--;
                int length = end - start;
                if (length <= prefix.Length || length > 32768) continue;
                string address = text.Substring(start, length);
                if (address.StartsWith("www.", StringComparison.OrdinalIgnoreCase))
                    address = "https://" + address;

                Uri target = WebTarget(address);
                if (target != null) yield return new WebLink(start, length, target);
            }
        }

        internal static Uri WebTarget(string address)
        {
            if (address.Length > 32768 || !(address.StartsWith("http://", StringComparison.OrdinalIgnoreCase) ||
                address.StartsWith("https://", StringComparison.OrdinalIgnoreCase))) return null;
            foreach (char c in address)
                if (Char.IsWhiteSpace(c) || Char.IsControl(c) || Char.GetUnicodeCategory(c) == UnicodeCategory.Format ||
                    c == '\\' || c == '<' || c == '>' || c == '"') return null;
            Uri target;
            return Uri.TryCreate(address, UriKind.Absolute, out target) &&
                (target.Scheme == Uri.UriSchemeHttp || target.Scheme == Uri.UriSchemeHttps) &&
                target.Host.Length > 0 && target.UserInfo.Length == 0 && target.HostNameType != UriHostNameType.Basic
                ? target : null;
        }
    }
}
