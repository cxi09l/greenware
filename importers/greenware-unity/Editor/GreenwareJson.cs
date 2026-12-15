// A small JSON reader and writer for the parts of the sidecar JsonUtility cannot read: nested arrays (a box's
// axes, a hull's corners) and dictionaries (surface names, a project's own data). Objects become
// Dictionary<string, object>, arrays List<object>, numbers double, and true, false and null themselves.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace Greenware
{
    public static class GreenwareJson
    {
        public static object Parse(string text)
        {
            var i = 0;
            var value = Value(text, ref i);
            Space(text, ref i);
            if (i != text.Length) throw new FormatException("JSON: text after the value at " + i);
            return value;
        }

        static void Space(string s, ref int i)
        {
            while (i < s.Length && char.IsWhiteSpace(s[i])) i++;
        }

        static object Value(string s, ref int i)
        {
            Space(s, ref i);
            if (i >= s.Length) throw new FormatException("JSON: the text ends early");
            var c = s[i];
            if (c == '{')
            {
                var obj = new Dictionary<string, object>();
                i++;
                Space(s, ref i);
                if (s[i] == '}') { i++; return obj; }
                while (true)
                {
                    Space(s, ref i);
                    var key = Text(s, ref i);
                    Space(s, ref i);
                    if (s[i++] != ':') throw new FormatException("JSON: expected ':' at " + (i - 1));
                    obj[key] = Value(s, ref i);
                    Space(s, ref i);
                    if (s[i] == ',') { i++; continue; }
                    if (s[i++] == '}') return obj;
                    throw new FormatException("JSON: expected ',' or '}' at " + (i - 1));
                }
            }
            if (c == '[')
            {
                var list = new List<object>();
                i++;
                Space(s, ref i);
                if (s[i] == ']') { i++; return list; }
                while (true)
                {
                    list.Add(Value(s, ref i));
                    Space(s, ref i);
                    if (s[i] == ',') { i++; continue; }
                    if (s[i++] == ']') return list;
                    throw new FormatException("JSON: expected ',' or ']' at " + (i - 1));
                }
            }
            if (c == '"') return Text(s, ref i);
            if (s.Substring(i).StartsWith("true")) { i += 4; return true; }
            if (s.Substring(i).StartsWith("false")) { i += 5; return false; }
            if (s.Substring(i).StartsWith("null")) { i += 4; return null; }
            var start = i;
            while (i < s.Length && "+-0123456789.eE".IndexOf(s[i]) >= 0) i++;
            if (start == i) throw new FormatException("JSON: unexpected '" + c + "' at " + i);
            return double.Parse(s.Substring(start, i - start), NumberStyles.Float, CultureInfo.InvariantCulture);
        }

        static string Text(string s, ref int i)
        {
            if (s[i] != '"') throw new FormatException("JSON: expected a string at " + i);
            i++;
            var sb = new StringBuilder();
            while (s[i] != '"')
            {
                if (s[i] == '\\')
                {
                    i++;
                    var e = s[i++];
                    switch (e)
                    {
                        case 'n': sb.Append('\n'); break;
                        case 't': sb.Append('\t'); break;
                        case 'r': sb.Append('\r'); break;
                        case 'b': sb.Append('\b'); break;
                        case 'f': sb.Append('\f'); break;
                        case 'u': sb.Append((char)Convert.ToInt32(s.Substring(i, 4), 16)); i += 4; break;
                        default: sb.Append(e); break;
                    }
                }
                else sb.Append(s[i++]);
            }
            i++;
            return sb.ToString();
        }

        // The value back as JSON text, keys sorted, numbers as C# writes doubles round-trip.
        public static string Write(object v)
        {
            if (v == null) return "null";
            if (v is bool b) return b ? "true" : "false";
            if (v is double d) return d.ToString("R", CultureInfo.InvariantCulture);
            if (v is string str) return Quote(str);
            if (v is Dictionary<string, object> obj)
            {
                var keys = new List<string>(obj.Keys);
                keys.Sort(string.CompareOrdinal);
                return "{" + string.Join(", ", keys.ConvertAll(k => Quote(k) + ": " + Write(obj[k]))) + "}";
            }
            if (v is List<object> list) return "[" + string.Join(", ", list.ConvertAll(Write)) + "]";
            throw new ArgumentException("JSON: cannot write a " + v.GetType().Name);
        }

        static string Quote(string s)
        {
            var sb = new StringBuilder("\"");
            foreach (var c in s)
            {
                if (c == '"' || c == '\\') sb.Append('\\').Append(c);
                else if (c < ' ') sb.Append("\\u").Append(((int)c).ToString("x4"));
                else sb.Append(c);
            }
            return sb.Append('"').ToString();
        }
    }
}
