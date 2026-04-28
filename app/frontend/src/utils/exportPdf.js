/**
 * Sends a Markdown string to the backend to be converted to PDF.
 * 
 * @param {string} markdown - The markdown content to convert.
 * @param {string} filename - The suggested filename for the PDF.
 */
export async function downloadPdfFromMarkdown(markdown, filename) {
  try {
    const response = await fetch("/v1/export/pdf", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        markdown,
        filename
      }),
    });

    if (!response.ok) {
      const errorData = await response.json();
      throw new Error(errorData.detail || errorData.error || "Failed to generate PDF on backend");
    }

    // Receive the PDF as a blob
    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    
    // Trigger download
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    
    // Cleanup
    document.body.removeChild(anchor);
    window.URL.revokeObjectURL(url);
  } catch (error) {
    console.error("Backend PDF export failed:", error);
    alert(`Backend PDF export failed: ${error.message}`);
    throw error;
  }
}
