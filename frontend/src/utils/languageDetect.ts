/**
 * Shared Monaco Editor language detection covering 20+ programming, data, and IaC languages.
 */

export function detectMonacoLanguage(path: string | null): string {
  if (!path) return "plaintext";
  const lower = path.replace(/\\/g, "/").toLowerCase();
  const base = lower.split("/").pop() ?? lower;

  if (base === "dockerfile" || base.startsWith("dockerfile.") || lower.endsWith(".dockerfile")) {
    return "dockerfile";
  }
  if (base === "makefile" || base.endsWith(".mk")) return "makefile";
  if (lower.endsWith(".py") || lower.endsWith(".pyi")) return "python";
  if (lower.endsWith(".ts") || lower.endsWith(".tsx") || lower.endsWith(".mts") || lower.endsWith(".cts")) {
    return "typescript";
  }
  if (lower.endsWith(".js") || lower.endsWith(".jsx") || lower.endsWith(".mjs") || lower.endsWith(".cjs")) {
    return "javascript";
  }
  if (lower.endsWith(".java")) return "java";
  if (
    lower.endsWith(".cpp") ||
    lower.endsWith(".cc") ||
    lower.endsWith(".cxx") ||
    lower.endsWith(".hpp") ||
    lower.endsWith(".hh") ||
    lower.endsWith(".hxx")
  ) {
    return "cpp";
  }
  if (lower.endsWith(".c") || lower.endsWith(".h")) return "c";
  if (lower.endsWith(".cs")) return "csharp";
  if (lower.endsWith(".go")) return "go";
  if (lower.endsWith(".rs")) return "rust";
  if (lower.endsWith(".kt") || lower.endsWith(".kts")) return "kotlin";
  if (lower.endsWith(".swift")) return "swift";
  if (lower.endsWith(".rb")) return "ruby";
  if (lower.endsWith(".php")) return "php";
  if (lower.endsWith(".sql")) return "sql";
  if (lower.endsWith(".yaml") || lower.endsWith(".yml")) return "yaml";
  if (lower.endsWith(".json") || lower.endsWith(".jsonc")) return "json";
  if (lower.endsWith(".toml") || lower.endsWith(".ini") || lower.endsWith(".cfg")) return "ini";
  if (lower.endsWith(".xml") || lower.endsWith(".csproj") || lower.endsWith(".pom")) return "xml";
  if (lower.endsWith(".html") || lower.endsWith(".htm")) return "html";
  if (lower.endsWith(".css") || lower.endsWith(".scss")) return "css";
  if (lower.endsWith(".md") || lower.endsWith(".mdx")) return "markdown";
  if (lower.endsWith(".sh") || lower.endsWith(".bash") || lower.endsWith(".zsh")) return "shell";
  if (lower.endsWith(".ps1")) return "powershell";
  if (lower.endsWith(".tf") || lower.endsWith(".hcl")) return "hcl";
  if (lower.endsWith(".conf")) return "nginx";
  return "plaintext";
}
