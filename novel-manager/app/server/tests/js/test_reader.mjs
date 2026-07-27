/**
 * reader.js 最小行为验证覆盖
 *
 * 使用 Node.js 内置 test runner (node:test) + jsdom 模拟 DOM，验证本轮新增的
 * 交互逻辑（阅读进度保存 + AJAX 章节导航 + popstate 前进/后退）：
 * 1. getScrollPercent — 纯函数逻辑单元测试
 * 2. 阅读进度保存 — beforeunload 走 fetch、页面隐藏走 sendBeacon、非法 bookId 不发送
 * 3. 30 秒自动保存定时器 — 仅在“页面可见 + 有滚动活动”时触发
 * 4. AJAX 章节导航 — 成功原地更新 DOM/进度/TOC/URL；边界章节不发请求；失败不部分更新
 * 5. popstate — 携带章节状态时加载对应章节，无状态时不请求
 *
 * 故障检出（对齐测试规范）：边界/异常路径（首末章无请求、AJAX 失败无部分更新、
 * 非法 bookId 无请求）均有断言——若上述交互逻辑被破坏（如边界判断/降级分支被删），
 * 对应用例即失败。
 *
 * 运行: node --test tests/js/test_reader.mjs （在 server 目录下执行）
 */
import { describe, it, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { JSDOM, VirtualConsole } from 'jsdom';
import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const READER_JS_PATH = resolve(__dirname, '../../static/js/pages/reader.js');
const readerScript = readFileSync(READER_JS_PATH, 'utf-8');

/**
 * 创建最小 DOM 环境，模拟 reader.html 的关键元素（IDs 与模板保持一致）。
 */
function createMinimalDOM({ bookId, chapterIndex, totalChapters }) {
  let tocItems = '';
  for (let i = 1; i <= totalChapters; i++) {
    const current = i === chapterIndex ? ' current' : '';
    tocItems += `<a class="reader-toc-item${current}" data-chapter-index="${i}">第${i}章</a>\n`;
  }

  const html = `<!DOCTYPE html>
<html><body>
  <div class="reader-page theme-light" id="reader-page"
       data-book-id="${bookId}"
       data-chapter-index="${chapterIndex}"
       data-total-chapters="${totalChapters}"
       data-book-title="测试书"
       data-read-url-template="/read/1"
       data-back-url="/book/1">
    <div class="reader-loading" id="reader-loading"></div>
    <div id="reader-toolbar">
      <div id="reader-toolbar-title">测试书 · 第${chapterIndex}章 旧章节标题</div>
    </div>
    <div id="reader-tap-zone-top"></div>
    <div id="reader-content-area">
      <article id="reader-content">
        <h1 id="chapter-title">旧章节标题</h1>
        <span id="chapter-word-count">100 字</span>
        <div id="chapter-body"><p>旧内容</p></div>
      </article>
    </div>
    <div id="reader-bottom-bar">
      <button id="btn-prev"></button>
      <span id="reader-progress-text">${chapterIndex} / ${totalChapters}</span>
      <div id="reader-progress-fill"></div>
      <span id="reader-progress-percent">0%</span>
      <button id="btn-next"></button>
    </div>
    <div id="reader-tap-zone-bottom"></div>
    <div id="settings-overlay"></div>
    <div id="settings-panel"></div>
    <div id="toc-overlay"></div>
    <div id="toc-panel"><div id="toc-list">${tocItems}</div></div>
  </div>
</body></html>`;

  const virtualConsole = new VirtualConsole();
  // 抑制 jsdom 对整页导航（location.href 赋值）的 "not implemented" 噪声
  virtualConsole.on('jsdomError', () => {});

  return new JSDOM(html, {
    url: `http://localhost:5000/read/1?chapter=${chapterIndex}`,
    runScripts: 'dangerously',
    resources: 'usable',
    pretendToBeVisual: true,
    virtualConsole,
  });
}

// 记录已创建的 window，测试结束后关闭以取消 reader.js 注册的真实定时器
const openWindows = [];
afterEach(() => {
  while (openWindows.length) openWindows.pop().close();
});

/**
 * 在 jsdom 环境中执行 reader.js 并返回可观测桩。
 *
 * @param {object} options
 *   - bookId / chapterIndex / totalChapters：写入 #reader-page 的 data 属性；
 *   - chapterResponse：/api/chapters/ 的模拟响应（{ ok, status, data }），缺省成功空数据。
 */
function loadReaderScript(options = {}) {
  const {
    bookId = '1',
    chapterIndex = 2,
    totalChapters = 5,
    chapterResponse = null,
  } = options;

  const dom = createMinimalDOM({ bookId, chapterIndex, totalChapters });
  const { window } = dom;
  openWindows.push(window);

  // 记录所有 fetch 调用；按 URL 前缀返回进度保存/章节加载两类模拟响应
  const fetchCalls = [];
  window.fetch = function (url, opts) {
    fetchCalls.push({ url: String(url), opts });
    if (String(url).startsWith('/api/chapters/')) {
      const r = chapterResponse || { ok: true, data: {} };
      return Promise.resolve({
        ok: r.ok !== false,
        status: r.status || 200,
        json: () => Promise.resolve(r.data || {}),
      });
    }
    return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
  };

  // 记录 sendBeacon 调用（页面隐藏时的进度保存通道）
  const beaconCalls = [];
  window.navigator.sendBeacon = function (url, blob) {
    beaconCalls.push({ url: String(url), blob });
    return true;
  };

  // 捕获 setInterval 回调（30 秒自动保存），避免真实定时器拖住测试进程，
  // 并使定时逻辑可被同步、确定性地触发。
  const intervalCallbacks = [];
  window.setInterval = function (fn) {
    intervalCallbacks.push(fn);
    return 0;
  };

  // 执行 reader.js
  const scriptEl = window.document.createElement('script');
  scriptEl.textContent = readerScript;
  window.document.body.appendChild(scriptEl);

  return { dom, window, fetchCalls, beaconCalls, intervalCallbacks };
}

/** 覆写 document.visibilityState（jsdom 中为只读原型 getter，用实例属性遮蔽）。 */
function setVisibility(win, state) {
  Object.defineProperty(win.document, 'visibilityState', {
    value: state,
    configurable: true,
  });
}

/** 等待一个宏任务，让 loadChapterAjax 的 await 链完成。 */
function tick() {
  return new Promise((r) => setTimeout(r, 0));
}

function progressCalls(fetchCalls) {
  return fetchCalls.filter((c) => c.url === '/api/reading/progress');
}

function chapterCalls(fetchCalls) {
  return fetchCalls.filter((c) => c.url.startsWith('/api/chapters/'));
}

// ─── 纯函数逻辑单元测试 ───────────────────────────────────────────────────────

describe('reader.js — getScrollPercent (纯函数逻辑)', () => {
  // getScrollPercent 在 IIFE 内部，提取其核心算式独立验证
  function getScrollPercent(scrollTop, scrollHeight, clientHeight) {
    const sh = scrollHeight - clientHeight;
    if (sh <= 0) return 0;
    return Math.round((scrollTop / sh) * 100);
  }

  it('内容不可滚动（scrollHeight <= clientHeight）时应返回 0', () => {
    assert.equal(getScrollPercent(0, 500, 500), 0);
    assert.equal(getScrollPercent(0, 300, 500), 0);
  });

  it('滚动到中部应四舍五入为百分比', () => {
    assert.equal(getScrollPercent(500, 1500, 500), 50);
    assert.equal(getScrollPercent(333, 1500, 500), 33);
  });

  it('滚动到底部应返回 100', () => {
    assert.equal(getScrollPercent(1000, 1500, 500), 100);
  });
});

// ─── 阅读进度保存 ─────────────────────────────────────────────────────────────

describe('reader.js — 阅读进度保存', () => {
  it('beforeunload 时应通过 fetch POST /api/reading/progress 保存进度', () => {
    const { window: win, fetchCalls } = loadReaderScript();
    setVisibility(win, 'visible');

    win.dispatchEvent(new win.Event('beforeunload'));

    const calls = progressCalls(fetchCalls);
    assert.equal(calls.length, 1, '应恰好发送一次进度保存请求');
    assert.equal(calls[0].opts.method, 'POST');
    const body = JSON.parse(calls[0].opts.body);
    assert.equal(body.book_id, 1);
    assert.equal(body.chapter_index, 2);
    assert.equal(typeof body.scroll_percent, 'number');
  });

  it('页面隐藏（visibilitychange → hidden）时应优先使用 sendBeacon', () => {
    const { window: win, fetchCalls, beaconCalls } = loadReaderScript();
    setVisibility(win, 'hidden');

    win.document.dispatchEvent(new win.Event('visibilitychange'));

    assert.equal(beaconCalls.length, 1, '应恰好调用一次 sendBeacon');
    assert.equal(beaconCalls[0].url, '/api/reading/progress');
    assert.ok(beaconCalls[0].blob instanceof win.Blob, '负载应为 Blob');
    assert.equal(beaconCalls[0].blob.type, 'application/json');
    assert.equal(progressCalls(fetchCalls).length, 0, '隐藏时不应再走 fetch');
  });

  it('bookId 非法时不应发送任何进度请求', () => {
    const { window: win, fetchCalls, beaconCalls } = loadReaderScript({ bookId: '' });
    setVisibility(win, 'visible');

    win.dispatchEvent(new win.Event('beforeunload'));

    assert.equal(progressCalls(fetchCalls).length, 0);
    assert.equal(beaconCalls.length, 0);
  });

  it('30 秒定时器仅在页面可见且有滚动活动时保存一次', () => {
    const { window: win, fetchCalls, intervalCallbacks } = loadReaderScript();
    setVisibility(win, 'visible');
    assert.equal(intervalCallbacks.length, 1, '应注册一个自动保存定时器');

    // 无滚动活动 → 不保存
    intervalCallbacks[0]();
    assert.equal(progressCalls(fetchCalls).length, 0);

    // 产生滚动活动 → 下个周期保存一次
    win.document.getElementById('reader-content-area')
      .dispatchEvent(new win.Event('scroll'));
    intervalCallbacks[0]();
    assert.equal(progressCalls(fetchCalls).length, 1);

    // 滚动标志已复位 → 不重复保存
    intervalCallbacks[0]();
    assert.equal(progressCalls(fetchCalls).length, 1);
  });
});

// ─── AJAX 章节导航 ────────────────────────────────────────────────────────────

describe('reader.js — AJAX 章节导航', () => {
  it('navigateChapter(1) 成功时应原地更新内容/进度/TOC/URL', async () => {
    const { window: win, fetchCalls } = loadReaderScript({
      chapterIndex: 2,
      totalChapters: 5,
      chapterResponse: {
        ok: true,
        data: {
          title: '第三章标题',
          content: '<p>第三章内容</p>',
          word_count: 1234,
          total_chapters: 5,
        },
      },
    });
    setVisibility(win, 'visible');

    win.navigateChapter(1);
    await tick();
    await tick();

    // 请求了正确章节
    const chapters = chapterCalls(fetchCalls);
    assert.equal(chapters.length, 1);
    assert.equal(chapters[0].url, '/api/chapters/1/3');

    const doc = win.document;
    // 内容原地更新
    assert.equal(doc.getElementById('chapter-title').textContent, '第三章标题');
    assert.equal(doc.getElementById('chapter-body').innerHTML, '<p>第三章内容</p>');
    assert.equal(doc.getElementById('chapter-word-count').textContent, '1234 字');
    // 进度条与按钮
    assert.equal(doc.getElementById('reader-progress-text').textContent, '3 / 5');
    assert.equal(doc.getElementById('reader-progress-percent').textContent, '60%');
    assert.equal(doc.getElementById('btn-prev').disabled, false);
    assert.equal(doc.getElementById('btn-next').disabled, false);
    // 工具栏标题
    assert.ok(doc.getElementById('reader-toolbar-title').textContent.includes('第3章'));
    // TOC 高亮迁移
    const current = doc.querySelectorAll('#toc-list .reader-toc-item.current');
    assert.equal(current.length, 1);
    assert.equal(current[0].dataset.chapterIndex, '3');
    // URL 同步（pushState）
    assert.ok(win.location.search.includes('chapter=3'));
    // 切换前 + 成功后各保存一次进度
    assert.equal(progressCalls(fetchCalls).length, 2);
    // 加载遮罩已隐藏
    assert.ok(doc.getElementById('reader-loading').classList.contains('hidden'));
  });

  it('首章时 navigateChapter(-1) 不应发起任何请求', async () => {
    const { window: win, fetchCalls } = loadReaderScript({ chapterIndex: 1 });

    win.navigateChapter(-1);
    await tick();

    assert.equal(fetchCalls.length, 0, '越界导航不应发起任何请求');
  });

  it('末章时 navigateChapter(1) 不应发起任何请求', async () => {
    const { window: win, fetchCalls } = loadReaderScript({
      chapterIndex: 5,
      totalChapters: 5,
    });

    win.navigateChapter(1);
    await tick();

    assert.equal(fetchCalls.length, 0, '越界导航不应发起任何请求');
  });

  it('AJAX 失败时不应部分更新内容（走整页刷新降级）', async () => {
    const { window: win } = loadReaderScript({
      chapterResponse: { ok: false, status: 500 },
    });
    setVisibility(win, 'visible');

    win.navigateChapter(1);
    await tick();
    await tick();

    const doc = win.document;
    assert.equal(doc.getElementById('chapter-title').textContent, '旧章节标题',
      '失败时章节标题不应被改写');
    assert.equal(doc.getElementById('chapter-body').innerHTML, '<p>旧内容</p>',
      '失败时正文不应被改写');
    assert.ok(doc.getElementById('reader-loading').classList.contains('hidden'),
      '失败后加载遮罩应恢复隐藏');
  });
});

// ─── 浏览器前进/后退 (popstate) ───────────────────────────────────────────────

describe('reader.js — popstate 前进/后退', () => {
  it('popstate 携带章节状态时应加载对应章节', async () => {
    const { window: win, fetchCalls } = loadReaderScript({
      chapterResponse: {
        ok: true,
        data: { title: '第四章标题', content: '<p>第四章内容</p>', total_chapters: 5 },
      },
    });
    setVisibility(win, 'visible');

    win.dispatchEvent(new win.PopStateEvent('popstate', { state: { chapter: 4 } }));
    await tick();
    await tick();

    const chapters = chapterCalls(fetchCalls);
    assert.equal(chapters.length, 1);
    assert.equal(chapters[0].url, '/api/chapters/1/4');
    assert.equal(win.document.getElementById('chapter-title').textContent, '第四章标题');
  });

  it('popstate 无章节状态时不应发起请求', async () => {
    const { window: win, fetchCalls } = loadReaderScript();

    win.dispatchEvent(new win.PopStateEvent('popstate', { state: null }));
    await tick();

    assert.equal(chapterCalls(fetchCalls).length, 0);
  });
});
