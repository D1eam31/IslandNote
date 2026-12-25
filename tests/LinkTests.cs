using System;

namespace IslandNote
{
    internal static class LinkTests
    {
        private static void Check(string note, params string[] expected)
        {
            int count = 0, offset = 0;
            foreach (WebLink link in Links.Find(note))
            {
                string actual = note.Substring(link.Start, link.Length);
                if (count >= expected.Length || actual != expected[count] ||
                    link.Start != note.IndexOf(expected[count], offset, StringComparison.Ordinal))
                    throw new Exception("Unexpected link: " + actual);
                string address = actual.StartsWith("www.", StringComparison.OrdinalIgnoreCase)
                    ? "https://" + actual : actual;
                if (link.Target.OriginalString != address)
                    throw new Exception("Unexpected target: " + link.Target.OriginalString);
                offset = link.Start + link.Length;
                count++;
            }
            if (count != expected.Length) throw new Exception("Missing link in: " + note);
        }

        public static void Run()
        {
            Check(null);
            Check("");
            Check("师兄说看这里：https://example.org/a，和www.example.org。", "https://example.org/a", "www.example.org");
            Check("“https://例子.测试/资料?页=1”\r\nHTTP://localhost:8080/test!",
                "https://例子.测试/资料?页=1", "HTTP://localhost:8080/test");
            Check("[参考](https://example.com/wiki/Test_(1))，(http://[::1]:8080/).",
                "https://example.com/wiki/Test_(1)", "http://[::1]:8080/");
            const string article = "https://mp.weixin.qq.com/s?__biz=MzA==&mid=1&idx=2&sn=a%3Db#wechat_redirect";
            Check("【" + article + "】\n" + article, article, article);
            Check("https://example.org?q=1,2&lang=zh, www.example.org/page;",
                "https://example.org?q=1,2&lang=zh", "www.example.org/page");
            Check("www.example.org\u200b参考资料 → HTTPS://example.org:443/path?",
                "www.example.org", "HTTPS://example.org:443/path");
            Check("javascript:alert(1) data:text/plain,x ftp://www.example.com file:///C:/www.example.com");
            Check("name@www.example.org somewww.invalid wronghttps://example.org");
            Check("https://bad.example@real.example http://:90 www. https:// http://bad:abc/");
            Check("https://example.org/" + new string('x', 40000) + "\nwww.test.org", "www.test.org");
        }
    }
}
