/**
 * Markdown & Table Renderer
 * Formats LLM responses, executive sales stage tables, and deal summaries into clean HTML.
 */

export function renderMarkdownHtml(markdownReport) {
  if (!markdownReport) return '';

  let text = markdownReport;

  // 1. Parse Markdown Tables (| Col 1 | Col 2 |)
  text = text.replace(/((?:^|\n)\|[^\n]+\|\r?\n\|[\s\-:|]+\|\r?\n(?:\|[^\n]+\|\r?\n?)+)/g, (tableBlock) => {
    const lines = tableBlock.trim().split('\n').filter(l => l.trim().startsWith('|'));
    if (lines.length < 2) return tableBlock;

    const parseRow = (line) => line.split('|').slice(1, -1).map(c => c.trim());
    const headerCols = parseRow(lines[0]);
    const bodyRows = lines.slice(2).map(parseRow);

    const thead = `<thead><tr style="background: rgba(56, 189, 248, 0.12); border-bottom: 2px solid rgba(56, 189, 248, 0.35);">${headerCols.map(c => `<th style="padding: 10px 14px; text-align: left; font-size: 11.5px; font-weight: 700; color: #38bdf8; text-transform: uppercase;">${c}</th>`).join('')}</tr></thead>`;
    
    const tbody = `<tbody>${bodyRows.map((row, idx) => `
      <tr style="background: ${idx % 2 === 0 ? 'rgba(255,255,255,0.02)' : 'rgba(255,255,255,0.05)'}; border-bottom: 1px solid var(--border-subtle);">
        ${row.map(c => `<td style="padding: 9px 14px; font-size: 12.5px; color: var(--text-primary); vertical-align: middle;">${c}</td>`).join('')}
      </tr>
    `).join('')}</tbody>`;

    return `<div style="overflow-x: auto; margin: 16px 0; border: 1px solid var(--border-subtle); border-radius: 8px; box-shadow: 0 4px 14px rgba(0,0,0,0.25);"><table style="width: 100%; border-collapse: collapse;">${thead}${tbody}</table></div>`;
  });

  // 2. Headers
  text = text
    .replace(/^#### (.*$)/gim, '<h4 style="font-size:13.5px; font-weight:700; color:#38bdf8; margin:16px 0 6px 0;">$1</h4>')
    .replace(/^### (.*$)/gim, '<h3 style="font-size:15px; font-weight:700; color:var(--text-primary); margin:18px 0 8px 0; border-bottom:1px solid var(--border-subtle); padding-bottom:5px;">$1</h3>')
    .replace(/^## (.*$)/gim, '<h2 style="font-size:17px; font-weight:800; color:var(--text-primary); margin:22px 0 10px 0; border-bottom:1px solid rgba(255,255,255,0.1); padding-bottom:6px;">$1</h2>')
    .replace(/^# (.*$)/gim, '<h1 style="font-size:20px; font-weight:800; color:var(--text-primary); margin:0 0 14px 0; border-bottom: 2px solid var(--border-subtle); padding-bottom: 8px;">$1</h1>');

  // 3. Bold, Italic & Inline Code
  text = text
    .replace(/\*\*(.*?)\*\*/g, '<strong style="color:var(--text-primary); font-weight:700;">$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/`([^`]+)`/g, '<code style="background:rgba(255,255,255,0.06); padding:2px 6px; border-radius:4px; font-family:monospace; font-size:12px; color:#38bdf8;">$1</code>');

  // 4. Numbered Lists (1. Item)
  text = text.replace(/(?:^|\n)(\d+\.\s+[^\n]+(?:\n(?!\d+\.|\*|-|#)[^\n]+)*)+/g, (match) => {
    const items = match.trim().split(/\n(?=\d+\.\s+)/);
    const liHtml = items.map(it => {
      const content = it.replace(/^\d+\.\s+/, '').trim();
      return `<li style="margin-bottom: 8px; line-height: 1.5; color: var(--text-primary);">${content}</li>`;
    }).join('');
    return `<ol style="padding-left: 24px; margin: 12px 0;">${liHtml}</ol>`;
  });

  // 5. Bullet Lists (* Item or - Item)
  text = text.replace(/(?:^|\n)([\*\-]\s+[^\n]+(?:\n(?![\*\-]|\d+\.|#)[^\n]+)*)+/g, (match) => {
    const items = match.trim().split(/\n(?=[\*\-]\s+)/);
    const liHtml = items.map(it => {
      const content = it.replace(/^[\*\-]\s+/, '').trim();
      return `<li style="margin-bottom: 6px; line-height: 1.5; color: var(--text-primary);">${content}</li>`;
    }).join('');
    return `<ul style="padding-left: 20px; margin: 10px 0;">${liHtml}</ul>`;
  });

  // 6. Horizontal Rules
  text = text.replace(/^---$/gim, '<hr style="border: 0; height: 1px; background: var(--border-subtle); margin: 16px 0;" />');

  // 7. Paragraphs
  const paragraphs = text.split(/\n{2,}/);
  text = paragraphs.map(p => {
    const trimmed = p.trim();
    if (!trimmed) return '';
    if (trimmed.startsWith('<h') || trimmed.startsWith('<div') || trimmed.startsWith('<ul') || trimmed.startsWith('<ol') || trimmed.startsWith('<hr')) {
      return trimmed;
    }
    return `<p style="margin-bottom: 12px; line-height: 1.6; color: var(--text-secondary);">${trimmed}</p>`;
  }).join('\n');

  return text;
}

