import { jsPDF } from "jspdf";
import { marked } from "marked";
import html2canvas from "html2canvas";

/**
 * Converts a Markdown string to a PDF and triggers a download.
 * 
 * @param {string} markdown - The markdown content to convert.
 * @param {string} filename - The suggested filename for the PDF.
 */
export async function downloadPdfFromMarkdown(markdown, filename) {
  // Convert Markdown to HTML
  const htmlContent = marked.parse(markdown);

  // Create a temporary hidden container to render the HTML
  const container = document.createElement("div");
  container.style.width = "750px"; 
  container.style.padding = "40px";
  container.style.fontFamily = "'Helvetica', 'Arial', sans-serif";
  container.style.color = "#333";
  container.style.lineHeight = "1.6";
  container.style.position = "absolute";
  container.style.left = "-9999px"; 
  container.innerHTML = htmlContent;

  // Add basic PDF-friendly styling
  const style = document.createElement("style");
  style.innerHTML = `
    h1 { font-size: 28px; margin-bottom: 20px; color: #111; border-bottom: 2px solid #333; padding-bottom: 10px; }
    h2 { font-size: 22px; margin-top: 30px; margin-bottom: 15px; color: #222; border-bottom: 1px solid #ddd; padding-bottom: 5px; }
    h3 { font-size: 18px; margin-top: 20px; margin-bottom: 10px; color: #444; }
    h4 { font-size: 16px; margin-top: 15px; margin-bottom: 5px; color: #555; font-weight: bold; }
    p { margin-bottom: 12px; }
    ul, ol { margin-bottom: 12px; padding-left: 25px; }
    li { margin-bottom: 5px; }
    table { width: 100%; border-collapse: collapse; margin: 20px 0; font-size: 14px; }
    th, td { border: 1px solid #ddd; padding: 10px; text-align: left; }
    th { background-color: #f8f8f8; font-weight: bold; color: #111; }
    blockquote { border-left: 4px solid #ddd; padding: 10px 20px; color: #666; font-style: italic; margin: 20px 0; background: #fafafa; }
    code { background: #f4f4f4; padding: 2px 4px; border-radius: 3px; font-family: monospace; font-size: 13px; }
    pre { background: #f4f4f4; padding: 15px; border-radius: 5px; overflow-x: auto; margin: 20px 0; }
    pre code { background: transparent; padding: 0; }
    hr { border: 0; border-top: 1px solid #eee; margin: 30px 0; }
    strong { color: #000; }
  `;
  container.appendChild(style);
  document.body.appendChild(container);

  // Initialize jsPDF
  const doc = new jsPDF({
    orientation: "p",
    unit: "px",
    format: "a4",
    hotfixes: ["px_rendering"]
  });

  try {
    // Render HTML to PDF
    await doc.html(container, {
      html2canvas: html2canvas,
      callback: function (doc) {
        doc.save(filename);
        document.body.removeChild(container);
      },
      x: 0,
      y: 0,
      width: 450, 
      windowWidth: 750 
    });
  } catch (error) {
    console.error("PDF generation error:", error);
    document.body.removeChild(container);
    throw error;
  }
}
