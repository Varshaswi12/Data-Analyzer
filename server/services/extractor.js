import * as pdfParseModule from 'pdf-parse';
import mammoth from 'mammoth';
import * as XLSX from 'xlsx';

export async function extractDocument(buffer, filename, extension) {
  const ext = (extension || filename.split('.').pop() || '').toLowerCase();

  if (!buffer || !Buffer.isBuffer(buffer)) {
    throw new Error(`Invalid file buffer provided for ${filename}`);
  }

  switch (ext) {
    case 'pdf':
      return await extractPdf(buffer);

    case 'docx':
    case 'doc':
      return await extractDocx(buffer);

    case 'csv':
    case 'tsv':
    case 'xlsx':
    case 'xls':
      return extractSpreadsheet(buffer);

    case 'ipynb':
      return extractNotebook(buffer);

    case 'txt':
    case 'md':
    case 'rtf':
    case 'odt':
    case 'py':
    case 'r':
    case 'json':
    case 'xml':
    default:
      return extractPlainText(buffer);
  }
}

/**
 * 1. PDF Extraction with per-page anchors ([Page 1], [Page 2], ...)
 */
async function extractPdf(buffer) {
  // Handle pdf-parse v2+ (PDFParse class)
  if (typeof pdfParseModule.PDFParse === 'function') {
    const parser = new pdfParseModule.PDFParse({ data: new Uint8Array(buffer) });
    const result = await parser.getText();
    await parser.destroy();

    const rawPages = Array.isArray(result.pages) ? result.pages : [];
    const pages = rawPages.map((p, idx) => ({
      pageNumber: p.num || idx + 1,
      label: `Page ${p.num || idx + 1}`,
      text: (p.text || '').trim(),
      tables: []
    }));

    // Fallback if pages array was empty but full text exists
    if (pages.length === 0 && result.text) {
      pages.push({
        pageNumber: 1,
        label: 'Page 1',
        text: result.text.trim(),
        tables: []
      });
    }

    const extractedText = pages
      .map((p) => `[Page ${p.pageNumber}]\n${p.text}`)
      .join('\n\n');

    return {
      extractedText,
      pages,
      pageCount: pages.length
    };
  }

  // Fallback for pdf-parse v1 (default function export)
  const pdfParse = pdfParseModule.default || pdfParseModule;
  const pages = [];

  const options = {
    pagerender: async function (pageData) {
      const textContent = await pageData.getTextContent();
      let lastY = null;
      let pageText = '';

      for (const item of textContent.items) {
        if (lastY === item.transform[5] || lastY === null) {
          pageText += item.str;
        } else {
          pageText += '\n' + item.str;
        }
        lastY = item.transform[5];
      }

      const cleanText = pageText.trim();
      pages.push({
        pageNumber: pageData.pageNumber,
        label: `Page ${pageData.pageNumber}`,
        text: cleanText,
        tables: []
      });

      return cleanText;
    }
  };

  await pdfParse(buffer, options);
  pages.sort((a, b) => a.pageNumber - b.pageNumber);

  const extractedText = pages
    .map((p) => `[Page ${p.pageNumber}]\n${p.text}`)
    .join('\n\n');

  return {
    extractedText,
    pages,
    pageCount: pages.length
  };
}

/**
 * 2. DOCX Extraction (Text + Tables)
 */
async function extractDocx(buffer) {
  const rawResult = await mammoth.extractRawText({ buffer });
  const htmlResult = await mammoth.convertToHtml({ buffer });

  const tables = [];
  const tableMatches = htmlResult.value.match(/<table[\s\S]*?<\/table>/gi) || [];

  tableMatches.forEach((tableHtml, idx) => {
    const rows = [];
    const trMatches = tableHtml.match(/<tr[\s\S]*?<\/tr>/gi) || [];
    trMatches.forEach((tr) => {
      const cells = [];
      const cellMatches = tr.match(/<(td|th)[\s\S]*?<\/\1>/gi) || [];
      cellMatches.forEach((cell) => {
        cells.push(cell.replace(/<[^>]+>/g, '').trim());
      });
      if (cells.length > 0) rows.push(cells);
    });
    if (rows.length > 0) {
      tables.push({ tableIndex: idx + 1, rows });
    }
  });

  const cleanText = (rawResult.value || '').trim();

  return {
    extractedText: `[Document Section 1]\n${cleanText}`,
    pages: [
      {
        pageNumber: 1,
        label: 'Document Body',
        text: cleanText,
        tables
      }
    ],
    pageCount: 1
  };
}

/**
 * 3. Spreadsheet Extraction (CSV, TSV, XLSX, XLS)
 */
function extractSpreadsheet(buffer) {
  const workbook = XLSX.read(buffer, { type: 'buffer' });
  const pages = [];

  workbook.SheetNames.forEach((sheetName, index) => {
    const sheet = workbook.Sheets[sheetName];
    const rows = XLSX.utils.sheet_to_json(sheet, { header: 1, defval: '' });
    const csvText = XLSX.utils.sheet_to_csv(sheet).trim();

    pages.push({
      pageNumber: index + 1,
      label: `Sheet: ${sheetName}`,
      text: csvText,
      tables: [{ tableIndex: 1, sheetName, rows }]
    });
  });

  const extractedText = pages
    .map((p) => `[${p.label}]\n${p.text}`)
    .join('\n\n');

  return {
    extractedText,
    pages,
    pageCount: pages.length
  };
}

/**
 * 4. Jupyter Notebook (.ipynb) Extraction
 */
function extractNotebook(buffer) {
  const raw = JSON.parse(buffer.toString('utf-8'));
  const cells = Array.isArray(raw.cells) ? raw.cells : [];

  const formattedCells = cells.map((cell, idx) => {
    const source = Array.isArray(cell.source) ? cell.source.join('') : String(cell.source || '');
    return `[Cell ${idx + 1} - ${cell.cell_type}]\n${source.trim()}`;
  });

  const combined = formattedCells.join('\n\n');

  return {
    extractedText: combined,
    pages: [
      {
        pageNumber: 1,
        label: 'Notebook Cells',
        text: combined,
        tables: []
      }
    ],
    pageCount: 1
  };
}

/**
 * 5. Plain Text & Code Files (.txt, .md, .py, .r, .json, etc.)
 */
function extractPlainText(buffer) {
  const text = buffer.toString('utf-8').trim();
  return {
    extractedText: `[Page 1]\n${text}`,
    pages: [
      {
        pageNumber: 1,
        label: 'Full Text',
        text,
        tables: []
      }
    ],
    pageCount: 1
  };
}
