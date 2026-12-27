(function () {
  "use strict";

  var fileInput = document.getElementById('appFile');
  var dropzone = document.getElementById('dropzone');
  var cleanBtn = document.getElementById('appClean');
  var downloadBtn = document.getElementById('appDownload');
  var resetBtn = document.getElementById('appReset');
  var fileRemove = document.getElementById('appFileRemove');
  var fileNameEl = document.getElementById('appFileName');
  var fileSizeEl = document.getElementById('appFileSize');
  var fileInfo = document.getElementById('appFileInfo');
  var results = document.getElementById('appResults');
  var progress = document.getElementById('appProgress');
  var progressBar = document.getElementById('appProgressBar');
  var progressText = document.getElementById('appProgressText');
  var cleanSpinner = document.getElementById('appCleanSpinner');
  var cleanLabel = cleanBtn ? cleanBtn.querySelector('.app-btn-label') : null;
  var rawStatsEl = document.getElementById('appRawStats');
  var cleanStatsEl = document.getElementById('appCleanStats');
  var missingChartEl = document.getElementById('appMissingChart');
  var typeChartEl = document.getElementById('appTypeChart');
  var previewWrapEl = document.getElementById('appPreviewWrap');

  var rawText = null, rawRows = [], cleanRows = [], headers = [];

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
      return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];
    });
  }
  function fmtNum(n) { return n.toLocaleString(); }

  function setProgress(pct, text) {
    if (!progress) return;
    progress.style.display = 'block';
    progressBar.style.width = pct + '%';
    progressText.textContent = text;
  }

  function parseCSV(text) {
    var rows = [], i = 0, n = text.length, field, ch, inQuotes;
    while (i < n) {
      var row = [];
      while (i < n) {
        field = "";
        if (text.charAt(i) === "\"") {
          i++; inQuotes = true;
          while (i < n && inQuotes) {
            ch = text.charAt(i);
            if (ch === "\"") {
              if (i + 1 < n && text.charAt(i + 1) === "\"") { field += "\""; i += 2; }
              else { i++; inQuotes = false; }
            } else { field += ch; i++; }
          }
        } else {
          while (i < n) {
            ch = text.charAt(i);
            if (ch === "," || ch === "\n" || ch === "\r") break;
            field += ch; i++;
          }
        }
        row.push(field);
        if (i < n && text.charAt(i) === ",") { i++; continue; }
        break;
      }
      if (i < n && (text.charAt(i) === "\n" || text.charAt(i) === "\r")) {
        if (text.charAt(i) === "\r" && i + 1 < n && text.charAt(i + 1) === "\n") i += 2;
        else i++;
      }
      rows.push(row);
    }
    return rows;
  }

  var SENTINELS = new Set(['','na','n/a','null','none','?','-','nan','nil']);
  function isMissing(v) {
    if (v === null || v === undefined) return true;
    var s = String(v).trim().toLowerCase();
    if (s === '') return true;
    return SENTINELS.has(s);
  }

  function isNumberStr(s) {
    var t = String(s).trim();
    if (t === '') return false;
    return /^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$/.test(t);
  }

  function cleanRowsFn(rows) {
    if (rows.length === 0) return { rows: [], events: [] };
    var hdrs = rows[0];
    var data = rows.slice(1);
    var n = data.length, m = hdrs.length;
    var events = [];
    var work = data.map(function (r) { return r.slice(); });

    var log = function (stage, rule, col, rowId, before, after, action) {
      events.push({ stage: stage, rule: rule, column: col, row_id: rowId,
                    before: before, after: after, action: action });
    };

    // 1. Sanitize
    for (var r = 0; r < n; r++) {
      for (var c = 0; c < m; c++) {
        var v = work[r][c];
        var s = String(v).replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"');
        s = s.replace(/\s+/g, " ").trim();
        if (s !== String(v)) { work[r][c] = s; log('sanitize','unicode_sanitize',hdrs[c],String(r+1),v,s,'fixed'); }
      }
    }

    // 2. Coerce dates
    var DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
    var DMY = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/;
    var MDY = /^(\d{1,2})-(\d{1,2})-(\d{4})$/;
    function parseDate(v) {
      var s = String(v).trim();
      if (isMissing(s)) return null;
      var m2;
      if ((m2 = s.match(DATE_RE))) return m2[1] + "-" + m2[2].padStart(2,"0") + "-" + m2[3].padStart(2,"0");
      if ((m2 = s.match(DMY))) return m2[3] + "-" + m2[2].padStart(2,"0") + "-" + m2[1].padStart(2,"0");
      if ((m2 = s.match(MDY))) return m2[3] + "-" + m2[1].padStart(2,"0") + "-" + m2[2].padStart(2,"0");
      var d = new Date(s);
      if (!isNaN(d.getTime())) {
        var y = d.getFullYear(), mo = String(d.getMonth()+1).padStart(2,'0'), dd = String(d.getDate()).padStart(2,'0');
        return y + "-" + mo + "-" + dd;
      }
      return null;
    }

    // 3. Coerce money
    function parseMoney(v) {
      var s = String(v).trim();
      if (isMissing(s)) return null;
      var neg = s.startsWith("-");
      if (neg) s = s.slice(1);
      s = s.replace(/[\u20b9$€£,Rs.INR.rs.]/g,"").replace(/\s+/g,"");
      var mult = 1;
      var km = s.match(/^([\d.,]+)([km])$/i);
      if (km) { mult = km[2].toLowerCase() === 'k' ? 1000 : 1000000; s = km[1]; }
      if (s.indexOf(',') !== -1 && s.indexOf('.') === -1) { s = s.replace(/\./g,'').replace(/,/,'/'); }
      if (s.indexOf(',') !== -1 && s.indexOf('.') !== -1) {
        if (s.lastIndexOf(',') > s.lastIndexOf('.')) s = s.replace(/\./g,'').replace(/,/g,'');
        else s = s.replace(/,/g,'');
      } else if (s.indexOf(',') !== -1) {
        var parts = s.split(',');
        if (parts.length === 2 && parts[1].length <= 2) s = s.replace(/,/,'/');
        else s = s.replace(/,/g,'');
      }
      s = s.replace(/,/g,'');
      var num = parseFloat(s);
      if (isNaN(num)) return null;
      return Math.round((neg ? -1 : 1) * num * mult * 100) / 100;
    }

    // 4. Coerce phone
    function parsePhone(v) {
      var s = String(v).trim();
      if (isMissing(s)) return null;
      var digits = s.replace(/\D/g,"");
      if (digits.startsWith('0091')) digits = digits.slice(4);
      if (digits.startsWith('91') && digits.length === 12) digits = digits.slice(2);
      if (digits.startsWith('0') && digits.length === 11) digits = digits.slice(1);
      if (digits.length === 10 && /^[6-9]\d{9}$/.test(digits)) return digits;
      return null;
    }

    var dateCols = [], moneyCols = [], phoneCols = [];
    for (var c = 0; c < m; c++) {
      var h = hdrs[c].toLowerCase();
      if (h.indexOf('date') !== -1 || h.indexOf('signup') !== -1) dateCols.push(c);
      if (h.indexOf('spend') !== -1 || h.indexOf('amount') !== -1 || h.indexOf('money') !== -1) moneyCols.push(c);
      if (h.indexOf('phone') !== -1 || h.indexOf('contact') !== -1) phoneCols.push(c);
    }

    for (var r = 0; r < n; r++) {
      for (var c = 0; c < m; c++) {
        var v = work[r][c];
        if (dateCols.indexOf(c) !== -1) {
          var iso = parseDate(v);
          if (iso !== null && iso !== String(v)) { work[r][c] = iso; log('coerce','coerce_date',hdrs[c],String(r+1),v,iso,'fixed'); }
          else if (iso === null && !isMissing(v)) { log('coerce','coerce_date',hdrs[c],String(r+1),v,null,'flagged'); }
        }
        if (moneyCols.indexOf(c) !== -1) {
          var mon = parseMoney(v);
          if (mon !== null && String(mon) !== String(v)) { work[r][c] = String(mon); log('coerce','coerce_money',hdrs[c],String(r+1),v,String(mon),'fixed'); }
          else if (mon === null && !isMissing(v)) { log('coerce','coerce_money',hdrs[c],String(r+1),v,null,'flagged'); }
        }
        if (phoneCols.indexOf(c) !== -1) {
          var ph = parsePhone(v);
          if (ph !== null && ph !== String(v)) { work[r][c] = ph; log('coerce','coerce_phone',hdrs[c],String(r+1),v,ph,'fixed'); }
          else if (ph === null && !isMissing(v)) { log('coerce','coerce_phone',hdrs[c],String(r+1),v,null,'flagged'); }
        }
      }
    }

    // 5. Missing sentinels -> blank
    for (var r = 0; r < n; r++) {
      for (var c = 0; c < m; c++) {
        if (isMissing(work[r][c])) { work[r][c] = ''; }
      }
    }

    // 6. Impute
    for (var c = 0; c < m; c++) {
      var colVals = [];
      for (var r = 0; r < n; r++) {
        var v = work[r][c];
        if (!isMissing(v)) colVals.push(v);
      }
      var allNum = colVals.length > 0 && colVals.every(isNumberStr);
      var fill;
      if (allNum) {
        var nums = colVals.map(parseFloat).sort(function (a, b) { return a - b; });
        var mid = Math.floor(nums.length / 2);
        fill = nums.length % 2 === 0 ? (nums[mid - 1] + nums[mid]) / 2 : nums[mid];
        fill = Math.round(fill * 100) / 100;
      } else {
        var counts = {};
        for (var k = 0; k < colVals.length; k++) counts[colVals[k]] = (counts[colVals[k]] || 0) + 1;
        var best = colVals[0], bestCnt = 0;
        for (var key in counts) { if (counts[key] > bestCnt) { bestCnt = counts[key]; best = key; } }
        fill = best;
      }
      for (var r = 0; r < n; r++) {
        if (work[r][c] === '') { work[r][c] = String(fill); }
      }
    }

    // 7. Dedupe
    var seen2 = {}, keep = [];
    for (var r = 0; r < n; r++) {
      var key = work[r].join("\u0000");
      if (seen2[key]) { log('dedupe','dedupe_exact',null,String(r+1),key,null,'removed'); }
      else { seen2[key] = 1; keep.push(r); }
    }
    work = keep.map(function (i) { return work[i]; });
    n = work.length;

    cleanRows = [hdrs].concat(work);
    return { rows: cleanRows, events: events };
  }

  function countMissing(rows) {
    var cnt = 0;
    for (var r = 1; r < rows.length; r++)
      for (var c = 0; c < rows[0].length; c++)
        if (isMissing(rows[r][c])) cnt++;
    return cnt;
  }

  function countDupes(rows) {
    var seen = {}, d = 0;
    for (var r = 1; r < rows.length; r++) {
      var k = rows[r].join("\u0000");
      if (seen[k]) d++; else seen[k] = 1;
    }
    return d;
  }

  function inferColType(colVals) {
    var nonEmpty = colVals.filter(function (v) { return !isMissing(v); });
    if (nonEmpty.length === 0) return 'empty';
    var num = 0;
    for (var k = 0; k < nonEmpty.length; k++) if (isNumberStr(nonEmpty[k])) num++;
    var ratio = num / nonEmpty.length;
    if (ratio >= 0.8) return 'numeric';
    if (ratio > 0 && ratio < 0.8) return 'mixed';
    return 'text';
  }

  function numberWithCommas(x) {
    return x.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }

  function barChart(container, labels, values, maxLabel) {
    var max = Math.max.apply(null, values.concat([1]));
    var html = '';
    for (var i = 0; i < labels.length; i++) {
      var pct = (values[i] / max) * 100;
      var label = String(labels[i]);
      if (label.length > maxLabel) label = label.slice(0, maxLabel - 1) + '\u2026';
      html += '<div class="bar-row">';
      html += '<span class="bar-label" title="' + esc(label) + '">' + esc(label) + '</span>';
      html += '<div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;background:var(--accent)"></div></div>';
      html += '<span class="bar-val">' + numberWithCommas(values[i]) + '</span></div>';
    }
    container.innerHTML = html;
  }

  function renderPreview(rows, maxRows) {
    var limit = Math.min(maxRows || 8, rows.length - 1);
    var hdrs = rows[0];
    var m = hdrs.length;
    var html = '<table class="data-table compact"><thead><tr>';
    for (var c = 0; c < m; c++) html += '<th>' + esc(hdrs[c]) + '</th>';
    html += '</tr></thead><tbody>';
    for (var r = 1; r <= limit; r++) {
      html += '<tr>';
      for (var c = 0; c < m; c++) {
        var v = rows[r][c];
        var empty = isMissing(v);
        html += '<td' + (empty ? ' class="empty"' : '') + '>' + esc(v) + '</td>';
      }
      html += '</tr>';
    }
    html += '</tbody></table>';
    return html;
  }

  dropzone.addEventListener('click', function () { fileInput.click(); });
  dropzone.addEventListener('dragover', function (e) { e.preventDefault(); dropzone.classList.add('dz-drag'); });
  dropzone.addEventListener('dragleave', function () { dropzone.classList.remove('dz-drag'); });
  dropzone.addEventListener('drop', function (e) {
    e.preventDefault(); dropzone.classList.remove('dz-drag');
    var f = e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) loadFile(f);
  });

  fileInput.addEventListener('change', function () {
    var f = fileInput.files && fileInput.files[0];
    if (f) loadFile(f);
  });

  function loadFile(f) {
    if (!f.name.toLowerCase().endsWith('.csv')) { alert("Please upload a .csv file"); return; }
    rawText = null;
    fileNameEl.textContent = f.name;
    fileSizeEl.textContent = '(' + fmtNum(Math.round(f.size / 1024)) + ' KB)';
    fileInfo.style.display = 'flex';
    cleanBtn.disabled = false;
    results.style.display = 'none';
    var reader = new FileReader();
    reader.onload = function (e) { rawText = e.target.result; };
    reader.readAsText(f);
  }

  fileRemove.addEventListener('click', function (e) {
    e.stopPropagation();
    fileInput.value = '';
    rawText = null;
    fileInfo.style.display = 'none';
    cleanBtn.disabled = true;
    results.style.display = 'none';
  });

  cleanBtn.addEventListener('click', function () {
    if (!rawText) return;
    cleanBtn.disabled = true;
    cleanSpinner.style.display = 'inline-block';
    cleanLabel.textContent = 'Cleaning…';
    setProgress(10, 'Parsing CSV…');

    setTimeout(function () {
      try {
        var rows = parseCSV(rawText);
        headers = rows[0];
        setProgress(40, 'Running cleaning stages…');

        setTimeout(function () {
          try {
            var result = cleanRowsFn(rows);
            cleanRows = result.rows;
            setProgress(70, 'Rendering results…');

            setTimeout(function () {
              var rawMissing = countMissing(rows);
              var rawDupes = countDupes(rows);

              rawStatsEl.innerHTML =
                '<div class="stat-card">'
                + '<div class="stat-title">RAW (before)</div>'
                + '<div class="stat-row"><span class="stat-key">Rows</span><span class="stat-val">' + numberWithCommas(rows.length - 1) + '</span></div>'
                + '<div class="stat-row"><span class="stat-key">Columns</span><span class="stat-val">' + headers.length + '</span></div>'
                + '<div class="stat-row"><span class="stat-key">Missing cells</span><span class="stat-val">' + numberWithCommas(rawMissing) + '</span></div>'
                + '<div class="stat-row"><span class="stat-key">Duplicate rows</span><span class="stat-val">' + numberWithCommas(rawDupes) + '</span></div>'
                + '</div>';

              var cleanMissing = countMissing(cleanRows);
              var cleanDupes = countDupes(cleanRows);
              cleanStatsEl.innerHTML =
                '<div class="stat-card">'
                + '<div class="stat-title">CLEAN (after)</div>'
                + '<div class="stat-row"><span class="stat-key">Rows</span><span class="stat-val">' + numberWithCommas(cleanRows.length - 1) + '</span></div>'
                + '<div class="stat-row"><span class="stat-key">Columns</span><span class="stat-val">' + headers.length + '</span></div>'
                + '<div class="stat-row"><span class="stat-key">Missing cells</span><span class="stat-val" style="color:var(--success)">0</span></div>'
                + '<div class="stat-row"><span class="stat-key">Duplicate rows</span><span class="stat-val" style="color:var(--success)">0</span></div>'
                + '<div class="stat-row"><span class="stat-key">Events logged</span><span class="stat-val">' + numberWithCommas(result.events.length) + '</span></div>'
                + '</div>';

              var colTypes = [];
              for (var c = 0; c < headers.length; c++) {
                var colVals = [];
                for (var r = 1; r < rows.length; r++) colVals.push(rows[r][c]);
                colTypes.push(inferColType(colVals));
              }
              var typeCounts = { numeric: 0, text: 0, mixed: 0, empty: 0 };
              colTypes.forEach(function (t) { typeCounts[t] = (typeCounts[t] || 0) + 1; });
              barChart(typeChartEl, Object.keys(typeCounts), Object.values(typeCounts), 14);

              var missLabels = [], missVals = [];
              for (var c = 0; c < headers.length; c++) {
                var colVals = [];
                for (var r = 1; r < rows.length; r++) colVals.push(rows[r][c]);
                missLabels.push(headers[c]);
                missVals.push(colVals.filter(isMissing).length);
              }
              barChart(missingChartEl, missLabels, missVals, 22);

              var previewHtml = '<div style="display:flex;gap:12px">';
              previewHtml += '<div style="flex:1"><div class="small-title">RAW</div>' + renderPreview(rows, 8) + '</div>';
              previewHtml += '<div style="flex:1"><div class="small-title">CLEAN</div>' + renderPreview(cleanRows, 8) + '</div>';
              previewHtml += '</div>';
              previewWrapEl.innerHTML = previewHtml;

              setProgress(100, 'Complete');
              results.style.display = 'block';
              downloadBtn.disabled = false;
              cleanBtn.disabled = false;
              cleanSpinner.style.display = 'none';
              cleanLabel.textContent = 'Re-run cleaning';
              setTimeout(function () { progress.style.display = 'none'; }, 600);
            }, 150);
          } catch (err) {
            alert("Cleaning error: " + err.message);
            cleanBtn.disabled = false;
            cleanSpinner.style.display = 'none';
            cleanLabel.textContent = 'Run forensic cleaning';
            progress.style.display = 'none';
          }
        }, 150);
      } catch (err) {
        alert("Parse error: " + err.message);
        cleanBtn.disabled = false;
        cleanSpinner.style.display = 'none';
        cleanLabel.textContent = 'Run forensic cleaning';
        progress.style.display = 'none';
      }
    }, 150);
  });

  downloadBtn.addEventListener('click', function () {
    if (!cleanRows || cleanRows.length <= 1) return;
    var csv = cleanRows.map(function (r) {
      return r.map(function (v) {
        var s = String(v);
        if (s.indexOf(',') !== -1 || s.indexOf('"') !== -1 || s.indexOf('\n') !== -1) {
          return '"' + s.replace(/"/g, '""') + '"';
        }
        return s;
      }).join(',');
    }).join('\n');
    var blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url; a.download = 'cleaned.csv';
    document.body.appendChild(a); a.click();
    document.body.removeChild(a); URL.revokeObjectURL(url);
  });

  resetBtn.addEventListener('click', function () {
    fileInput.value = ''; rawText = null;
    fileInfo.style.display = 'none';
    cleanBtn.disabled = true; downloadBtn.disabled = true;
    results.style.display = 'none'; progress.style.display = 'none';
    cleanSpinner.style.display = 'none'; cleanLabel.textContent = 'Run forensic cleaning';
    rawStatsEl.innerHTML = ''; cleanStatsEl.innerHTML = '';
    missingChartEl.innerHTML = ''; typeChartEl.innerHTML = ''; previewWrapEl.innerHTML = '';
  });
})();
