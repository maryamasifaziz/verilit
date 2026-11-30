// Print docs/tools/report.html to docs/VeriLit_Report.pdf (A4) with headless Chromium.
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.goto('file://' + path.join(__dirname, 'report.html'), { waitUntil: 'networkidle' });
  await p.pdf({ path: path.join(__dirname, '..', 'VeriLit_Report.pdf'), format: 'A4', printBackground: true,
    displayHeaderFooter: true, headerTemplate: '<span></span>',
    footerTemplate: '<div style="width:100%;text-align:center;font-size:8pt;color:#666"><span class="pageNumber"></span></div>' });
  await b.close();
})();
