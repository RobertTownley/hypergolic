const EXT_TO_LANGUAGE: Record<string, string> = {
  py: "python",
  ts: "typescript",
  tsx: "tsx",
  js: "javascript",
  jsx: "jsx",
  json: "json",
  css: "css",
  html: "html",
  md: "markdown",
  yaml: "yaml",
  yml: "yaml",
  toml: "toml",
  sh: "bash",
  bash: "bash",
  rs: "rust",
  go: "go",
  sql: "sql",
  xml: "xml",
  ini: "ini",
  cfg: "ini",
  dockerfile: "docker",
  makefile: "makefile",
};

export function languageForPath(path: string): string {
  const name = path.split("/").pop() ?? "";
  if (name === "Dockerfile") return "docker";
  if (name === "Makefile") return "makefile";
  const dot = name.lastIndexOf(".");
  if (dot <= 0) return "text";
  return EXT_TO_LANGUAGE[name.slice(dot + 1).toLowerCase()] ?? "text";
}
