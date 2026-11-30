// assets/app.js — charts, TOC scrollspy, quiz, checklist
(function () {
  'use strict';

  var style = getComputedStyle(document.documentElement);
  var accent = style.getPropertyValue('--accent').trim();
  var accent2 = style.getPropertyValue('--accent2').trim();
  var ink = style.getPropertyValue('--ink').trim();
  var muted = style.getPropertyValue('--muted').trim();
  var rule = style.getPropertyValue('--rule').trim();
  var bg2 = style.getPropertyValue('--bg2').trim();
  var ok = style.getPropertyValue('--ok').trim();
  var warn = style.getPropertyValue('--warn').trim();

  /* ============ 1. Progress bar ============ */
  var progress = document.getElementById('progress');
  function updateProgress() {
    var h = document.documentElement;
    var scrollTop = h.scrollTop || document.body.scrollTop;
    var scrollHeight = h.scrollHeight - h.clientHeight;
    progress.style.width = (scrollHeight > 0 ? (scrollTop / scrollHeight) * 100 : 0) + '%';
  }

  /* ============ 2. TOC scrollspy + breadcrumb ============ */
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll('.toc a'));
  var targets = tocLinks.map(function (a) {
    return document.querySelector(a.getAttribute('href'));
  }).filter(Boolean);
  var crumb = document.getElementById('crumb');

  function updateSpy() {
    var scrollPos = (document.documentElement.scrollTop || document.body.scrollTop) + 120;
    var currentId = null;
    for (var i = 0; i < targets.length; i++) {
      if (targets[i].offsetTop <= scrollPos) currentId = targets[i].id;
    }
    tocLinks.forEach(function (a) {
      a.classList.toggle('active', a.getAttribute('href') === '#' + currentId);
    });
    if (currentId && crumb) {
      var active = tocLinks.filter(function (a) { return a.getAttribute('href') === '#' + currentId; })[0];
      if (active) crumb.textContent = active.textContent.trim();
    }
  }

  /* ============ 3. Smooth scroll with offset ============ */
  tocLinks.forEach(function (a) {
    a.addEventListener('click', function (e) {
      var el = document.querySelector(a.getAttribute('href'));
      if (!el) return;
      e.preventDefault();
      var top = el.getBoundingClientRect().top + (window.pageYOffset || document.documentElement.scrollTop) - 78;
      window.scrollTo({ top: top, behavior: 'smooth' });
    });
  });

  /* ============ 4. Checklist (localStorage) ============ */
  var KEY = 'seekdb-lab1-checklist';
  var saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { saved = {}; }
  document.querySelectorAll('#checklist li').forEach(function (li) {
    var box = li.querySelector('.bx');
    var idx = box.getAttribute('data-i');
    if (saved[idx]) li.classList.add('done');
    box.addEventListener('click', function () {
      li.classList.toggle('done');
      saved[idx] = li.classList.contains('done');
      try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch (e) {}
    });
  });

  /* ============ 5. Quiz ============ */
  document.querySelectorAll('.quiz').forEach(function (quiz) {
    var correct = quiz.getAttribute('data-answer');
    var explain = quiz.getAttribute('data-explain') || '';
    var btn = quiz.querySelector('.q-btn');
    var fb = quiz.querySelector('.q-feedback');

    btn.addEventListener('click', function () {
      var picked = quiz.querySelector('input:checked');
      if (!picked) {
        fb.className = 'q-feedback show no';
        fb.innerHTML = '请先选择一个选项。';
        return;
      }
      var val = picked.value;
      var isRight = (val === correct);
      fb.className = 'q-feedback show ' + (isRight ? 'ok' : 'no');
      fb.innerHTML = (isRight ? '✓ 正确。' : '✗ 不正确，正确答案是 ' + correct.toUpperCase() + '。')
        + '<br>' + explain;
      quiz.querySelectorAll('.opt').forEach(function (o) {
        var r = o.querySelector('input');
        if (r.value === correct) {
          o.style.borderColor = ok;
          o.style.background = 'var(--ok-soft)';
        } else if (r === picked) {
          o.style.borderColor = '#c0392b';
          o.style.background = 'rgba(192,57,43,.06)';
        } else {
          o.style.borderColor = '';
          o.style.background = '';
        }
      });
    });
  });

  /* ============ 6. Charts ============ */
  function baseTooltip() {
    return {
      trigger: 'axis',
      appendToBody: true,
      backgroundColor: ink,
      borderWidth: 0,
      textStyle: { color: bg2, fontSize: 12 },
      axisPointer: { type: 'shadow', shadowStyle: { color: accent + '14' } }
    };
  }

  /* --- Chart: three Recall metrics --- */
  var elRecall = document.getElementById('chart-recall');
  if (elRecall && window.echarts) {
    var chartRecall = echarts.init(elRecall, null, { renderer: 'svg' });
    chartRecall.setOption({
      animation: false,
      color: [accent, accent2, warn],
      grid: { top: 46, right: 26, bottom: 34, left: 56 },
      legend: {
        top: 4, left: 0, itemWidth: 14, itemHeight: 9, itemGap: 18,
        textStyle: { color: muted, fontSize: 12 }
      },
      tooltip: baseTooltip(),
      xAxis: {
        type: 'category',
        data: ['Recall@1', 'Recall@3', 'Recall@5'],
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false },
        axisLabel: { color: ink, fontSize: 12 }
      },
      yAxis: {
        type: 'value',
        min: 0.6,
        max: 1,
        name: 'Recall',
        nameTextStyle: { color: muted, fontSize: 11, align: 'left' },
        splitLine: { lineStyle: { color: rule, type: 'dashed' } },
        axisLabel: { color: muted, fontSize: 11, formatter: '{value}' }
      },
      series: [
        {
          name: 'Gold Document', type: 'bar', barMaxWidth: 34,
          data: [0.9303, 0.9574, 0.9683],
          label: { show: true, position: 'top', color: ink, fontSize: 11, formatter: '{c}' }
        },
        {
          name: 'Answer Text', type: 'bar', barMaxWidth: 34,
          data: [0.7699, 0.9239, 0.9475],
          label: { show: true, position: 'top', color: ink, fontSize: 11, formatter: '{c}' }
        },
        {
          name: 'Gold Chunk', type: 'bar', barMaxWidth: 34,
          data: [0.7591, 0.9212, 0.9438],
          label: { show: true, position: 'top', color: ink, fontSize: 11, formatter: '{c}' }
        }
      ]
    });
    window.addEventListener('resize', function () { chartRecall.resize(); });
  }

  /* --- Chart: latency breakdown --- */
  var elLat = document.getElementById('chart-latency');
  if (elLat && window.echarts) {
    var chartLat = echarts.init(elLat, null, { renderer: 'svg' });
    chartLat.setOption({
      animation: false,
      grid: { top: 34, right: 62, bottom: 30, left: 150 },
      tooltip: Object.assign(baseTooltip(), { formatter: function (p) { return p[0].name + '<br/>' + p[0].value + ' 秒'; } }),
      xAxis: {
        type: 'value',
        max: 0.9,
        splitLine: { lineStyle: { color: rule, type: 'dashed' } },
        axisLabel: { color: muted, fontSize: 11, formatter: '{value}s' }
      },
      yAxis: {
        type: 'category',
        data: ['DeepSeek API 调用', 'SeekDB Top-3 检索', 'BGE 查询向量'],
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false },
        axisLabel: { color: ink, fontSize: 12 }
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 26,
          data: [
            { value: 0.78, itemStyle: { color: warn } },
            { value: 0.096425, itemStyle: { color: accent2 } },
            { value: 0.1215, itemStyle: { color: accent } }
          ],
          label: {
            show: true, position: 'right', color: ink, fontSize: 11.5,
            formatter: function (p) { return p.value + ' s'; }
          }
        }
      ]
    });
    window.addEventListener('resize', function () { chartLat.resize(); });
  }

  /* --- Chart: parameter effect directions --- */
  var elParams = document.getElementById('chart-params');
  if (elParams && window.echarts) {
    var chartParams = echarts.init(elParams, null, { renderer: 'svg' });
    chartParams.setOption({
      animation: false,
      grid: { top: 40, right: 34, bottom: 42, left: 58 },
      legend: { top: 2, left: 0, itemWidth: 14, itemHeight: 9, textStyle: { color: muted, fontSize: 12 } },
      tooltip: baseTooltip(),
      xAxis: {
        type: 'category',
        data: ['300 / 0', '300 / 50', '300 / 100', '150 / 50', '500 / 100'],
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false },
        axisLabel: { color: ink, fontSize: 11.5 }
      },
      yAxis: {
        type: 'value',
        min: 0,
        max: 1,
        name: '相对水平（定性示意）',
        nameTextStyle: { color: muted, fontSize: 11 },
        splitLine: { lineStyle: { color: rule, type: 'dashed' } },
        axisLabel: { color: muted, fontSize: 11 }
      },
      series: [
        {
          name: 'Gold Chunk 覆盖率', type: 'line', smooth: true, symbolSize: 7,
          data: [0.90, 0.9946, 1.0, 0.98, 1.0],
          lineStyle: { width: 2.5, color: accent },
          itemStyle: { color: accent }
        },
        {
          name: 'Gold Chunk Recall@1（预期趋势）', type: 'line', smooth: true, symbolSize: 7,
          data: [0.68, 0.73, 0.7591, 0.77, 0.71],
          lineStyle: { width: 2.5, color: accent2 },
          itemStyle: { color: accent2 }
        },
        {
          name: 'Chunk 数量（归一化）', type: 'line', smooth: true, symbolSize: 7,
          data: [0.66, 0.62, 0.66, 1.0, 0.45],
          lineStyle: { width: 2, color: warn, type: 'dashed' },
          itemStyle: { color: warn }
        }
      ]
    });
    window.addEventListener('resize', function () { chartParams.resize(); });
  }

  /* ============ 7. Scroll listeners ============ */
  var ticking = false;
  window.addEventListener('scroll', function () {
    if (!ticking) {
      window.requestAnimationFrame(function () {
        updateProgress();
        updateSpy();
        ticking = false;
      });
      ticking = true;
    }
  }, { passive: true });

  updateProgress();
  updateSpy();
})();
