/**
 * Triggers a browser download of a text file.
 * @param {string} content  - File contents (Markdown string)
 * @param {string} filename - Suggested filename for the download
 */
export function downloadMarkdownFile(content, filename) {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}
