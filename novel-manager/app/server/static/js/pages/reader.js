(function() {
  'use strict';
  var readerPage = document.getElementById('reader-page');
  var toolbar = document.getElementById('reader-toolbar');
  var bottomBar = document.getElementById('reader-bottom-bar');
  var content = document.getElementById('reader-content');
  var loading = document.getElementById('reader-loading');

  var currentChapterIndex = parseInt(readerPage.dataset.chapterIndex) || 1;
  var totalChapters = parseInt(readerPage.dataset.totalChapters) || 0;

  // ---- 加载状态 ----
  window.addEventListener('load', function() {
    setTimeout(function() {
      loading.classList.add('hidden');
    }, 300);
  });

  // ---- 工具栏自动隐藏 ----
  var toolbarVisible = true;
  var hideTimer = null;

  function showToolbars() {
    toolbar.classList.remove('hidden');
    bottomBar.classList.remove('hidden');
    toolbarVisible = true;
    resetHideTimer();
  }

  function hideToolbars() {
    if (document.getElementById('settings-panel').classList.contains('open') ||
        document.getElementById('toc-panel').classList.contains('open')) {
      return;
    }
    toolbar.classList.add('hidden');
    bottomBar.classList.add('hidden');
    toolbarVisible = false;
  }

  function resetHideTimer() {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(hideToolbars, 4000);
  }

  // 点击内容区域切换工具栏
  document.getElementById('reader-content-area').addEventListener('click', function() {
    if (toolbarVisible) {
      hideToolbars();
    } else {
      showToolbars();
    }
  });

  // 顶部/底部互动区域
  document.getElementById('reader-tap-zone-top').addEventListener('mouseenter', showToolbars);
  document.getElementById('reader-tap-zone-bottom').addEventListener('mouseenter', showToolbars);

  document.addEventListener('mousemove', function() {
    if (!toolbarVisible) return;
    resetHideTimer();
  });

  // 触摸设备支持
  document.addEventListener('touchstart', function() {
    if (!toolbarVisible) return;
    resetHideTimer();
  }, { passive: true });

  // 初始化隐藏定时器
  resetHideTimer();

  // ---- 键盘快捷键 ----
  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') {
      closeSettings();
      closeToc();
      return;
    }
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.tagName === 'SELECT') return;
    if (e.key === 'ArrowLeft') {
      navigateChapter(-1);
    } else if (e.key === 'ArrowRight') {
      navigateChapter(1);
    }
  });

  // ---- 设置面板 ----
  function openSettings() {
    document.getElementById('settings-overlay').classList.add('open');
    document.getElementById('settings-overlay').setAttribute('aria-hidden', 'false');
    document.getElementById('settings-panel').classList.add('open');
  }

  function closeSettings() {
    document.getElementById('settings-overlay').classList.remove('open');
    document.getElementById('settings-overlay').setAttribute('aria-hidden', 'true');
    document.getElementById('settings-panel').classList.remove('open');
    resetHideTimer();
  }

  document.getElementById('settings-overlay').addEventListener('click', closeSettings);

  // ---- 章节目录 ----
  function openToc() {
    document.getElementById('toc-overlay').classList.add('open');
    document.getElementById('toc-overlay').setAttribute('aria-hidden', 'false');
    document.getElementById('toc-panel').classList.add('open');

    var currentItem = document.querySelector('#toc-list .reader-toc-item.current');
    if (currentItem) {
      currentItem.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
  }

  function closeToc() {
    document.getElementById('toc-overlay').classList.remove('open');
    document.getElementById('toc-overlay').setAttribute('aria-hidden', 'true');
    document.getElementById('toc-panel').classList.remove('open');
    resetHideTimer();
  }

  document.getElementById('toc-overlay').addEventListener('click', closeToc);

  // ---- 阅读设置功能 ----
  function setFontSize(size) {
    document.documentElement.style.setProperty('--reader-font-size', size + 'px');
    document.getElementById('font-size-value').textContent = size + 'px';

    document.querySelectorAll('.reader-size-btn').forEach(function(btn) {
      btn.classList.remove('active');
    });
    if (size === 14) {
      document.querySelector('.reader-size-btn-small').classList.add('active');
    } else if (size === 18) {
      document.getElementById('font-size-medium').classList.add('active');
    } else if (size === 22) {
      document.querySelector('.reader-size-btn-large').classList.add('active');
    }

    saveReaderPref('fontSize', size);
  }

  function setFontFamily(family) {
    if (family) {
      content.style.fontFamily = family;
    } else {
      content.style.fontFamily = '';
    }
    saveReaderPref('fontFamily', family);
  }

  function setLineHeight(value) {
    document.documentElement.style.setProperty('--reader-line-height', value);
    document.getElementById('line-height-value').textContent = value;
    saveReaderPref('lineHeight', value);
  }

  function setContentWidth(value) {
    document.documentElement.style.setProperty('--reader-content-width', value + 'px');
    document.getElementById('content-width-value').textContent = value + 'px';
    saveReaderPref('contentWidth', value);
  }

  function setTheme(theme) {
    readerPage.classList.remove('theme-light', 'theme-dark', 'theme-sepia', 'theme-eyecare');
    readerPage.classList.add('theme-' + theme);

    document.querySelectorAll('.reader-theme-btn').forEach(function(btn) {
      btn.classList.remove('active');
    });
    document.getElementById('theme-btn-' + theme).classList.add('active');

    saveReaderPref('theme', theme);
  }

  // ---- 阅读进度保存 ----
  function getScrollPercent() {
    var area = document.getElementById('reader-content-area');
    if (!area) return 0;
    var st = area.scrollTop;
    var sh = area.scrollHeight - area.clientHeight;
    if (sh <= 0) return 0;
    return Math.round((st / sh) * 100);
  }

  function saveCurrentProgress() {
    var bookId = parseInt(readerPage.dataset.bookId);
    if (!bookId || currentChapterIndex < 1) return;

    var data = {
      book_id: bookId,
      chapter_index: currentChapterIndex,
      scroll_percent: getScrollPercent()
    };

    // 使用 sendBeacon 在页面卸载时可靠发送（不阻塞卸载）
    if (document.visibilityState === 'hidden' && navigator.sendBeacon) {
      var blob = new Blob([JSON.stringify(data)], { type: 'application/json' });
      navigator.sendBeacon('/api/reading/progress', blob);
      return;
    }

    fetch('/api/reading/progress', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    }).catch(function() {
      // 静默失败，不影响阅读体验
    });
  }

  // 定时自动保存（每 30 秒，仅在页面可见且有滚动活动时）
  var _hasUserScrolled = false;
  setInterval(function() {
    if (document.visibilityState === 'visible' && _hasUserScrolled) {
      saveCurrentProgress();
      _hasUserScrolled = false;
    }
  }, 30000);

  // 监听滚动活动
  document.getElementById('reader-content-area').addEventListener('scroll', function() {
    _hasUserScrolled = true;
  }, { passive: true });

  // 页面离开时保存进度
  window.addEventListener('beforeunload', function() {
    saveCurrentProgress();
  });

  // 页面隐藏时（切标签页/锁屏）也保存
  document.addEventListener('visibilitychange', function() {
    if (document.visibilityState === 'hidden') {
      saveCurrentProgress();
    }
  });

  // ---- 导航 (AJAX 优先，回退整页刷新) ----
  var bookId = parseInt(readerPage.dataset.bookId);

  function updateProgress(chapterIdx, total) {
    currentChapterIndex = chapterIdx;
    totalChapters = total;
    var pct = total > 0 ? Math.round((chapterIdx / total) * 100) : 0;
    document.getElementById('reader-progress-text').textContent = chapterIdx + ' / ' + total;
    document.getElementById('reader-progress-fill').style.width = pct + '%';
    document.getElementById('reader-progress-percent').textContent = pct + '%';
    // 更新按钮状态
    var btnPrev = document.getElementById('btn-prev');
    var btnNext = document.getElementById('btn-next');
    if (btnPrev) btnPrev.disabled = (chapterIdx <= 1);
    if (btnNext) btnNext.disabled = (chapterIdx >= total);
  }

  function updateToolbarTitle(chapterIdx, chapterTitle) {
    var titleEl = document.getElementById('reader-toolbar-title');
    if (titleEl) {
      var bookTitle = readerPage.dataset.bookTitle || '';
      titleEl.textContent = bookTitle + ' \u00B7 第' + chapterIdx + '章 ' + chapterTitle;
    }
  }

  async function loadChapterAjax(chapterIndex) {
    try {
      var resp = await fetch('/api/chapters/' + bookId + '/' + chapterIndex);
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      var data = await resp.json();

      // 更新章节标题
      var titleEl = document.getElementById('chapter-title');
      if (titleEl) titleEl.textContent = data.title;

      // 更新字数
      var wcEl = document.getElementById('chapter-word-count');
      if (wcEl) wcEl.textContent = (data.word_count || 0) + ' 字';

      // 更新正文内容
      var bodyEl = document.getElementById('chapter-body');
      if (bodyEl) bodyEl.innerHTML = data.content || '';

      // 更新进度条和按钮
      var total = data.total_chapters || totalChapters || 0;
      updateProgress(chapterIndex, total);

      // 更新工具栏标题
      updateToolbarTitle(chapterIndex, data.title);

      // 更新 URL（支持浏览器前进/后退）
      var url = new URL(window.location.href);
      url.searchParams.set('chapter', chapterIndex);
      history.pushState({ chapter: chapterIndex }, '', url.toString());

      // 更新 TOC 高亮
      var prevCurrent = document.querySelector('#toc-list .reader-toc-item.current');
      if (prevCurrent) prevCurrent.classList.remove('current');
      var newCurrent = document.querySelector('#toc-list .reader-toc-item[data-chapter-index="' + chapterIndex + '"]');
      if (newCurrent) newCurrent.classList.add('current');

      // 滚动到顶部
      var area = document.getElementById('reader-content-area');
      if (area) area.scrollTop = 0;

      // 保存进度
      saveCurrentProgress();

      loading.classList.add('hidden');
      return true;
    } catch (err) {
      // AJAX 失败，回退到整页刷新
      loading.classList.add('hidden');
      return false;
    }
  }

  function navigateChapter(direction) {
    var newIndex = currentChapterIndex + direction;
    if (newIndex < 1 || newIndex > totalChapters) return;

    // 切换前保存进度
    saveCurrentProgress();

    loading.classList.remove('hidden');

    // 优先 AJAX 加载
    loadChapterAjax(newIndex).then(function(success) {
      if (!success) {
        // 降级：整页刷新
        var readUrlTemplate = readerPage.dataset.readUrlTemplate;
        if (readUrlTemplate) {
          var url = new URL(readUrlTemplate, window.location.href);
          url.searchParams.set('chapter', newIndex);
          window.location.href = url.toString();
        } else {
          window.location.href = window.location.pathname + '?chapter=' + newIndex;
        }
      }
    });
  }

  // 浏览器前进/后退
  window.addEventListener('popstate', function(e) {
    if (e.state && e.state.chapter) {
      loading.classList.remove('hidden');
      loadChapterAjax(e.state.chapter).then(function(success) {
        if (!success) {
          window.location.reload();
        }
      });
    }
  });

  function goBack() {
    // 使用 data 属性中的返回 URL
    var backUrl = readerPage.dataset.backUrl;
    if (backUrl) {
      window.location.href = backUrl;
    } else {
      window.location.href = '/';
    }
  }

  // ---- 偏好持久化 (localStorage) ----
  function saveReaderPref(key, value) {
    try {
      var prefs = JSON.parse(localStorage.getItem('reader_prefs') || '{}');
      prefs[key] = value;
      localStorage.setItem('reader_prefs', JSON.stringify(prefs));
    } catch (e) {
      // localStorage 不可用时静默失败
    }
  }

  function loadReaderPrefs() {
    try {
      var prefs = JSON.parse(localStorage.getItem('reader_prefs') || '{}');
      if (prefs.fontSize) setFontSize(prefs.fontSize);
      if (prefs.fontFamily) {
        document.getElementById('font-family-select').value = prefs.fontFamily;
        setFontFamily(prefs.fontFamily);
      }
      if (prefs.lineHeight) {
        document.getElementById('line-height-slider').value = prefs.lineHeight;
        setLineHeight(prefs.lineHeight);
      }
      if (prefs.contentWidth) {
        document.getElementById('content-width-slider').value = prefs.contentWidth;
        setContentWidth(prefs.contentWidth);
      }
      if (prefs.theme) setTheme(prefs.theme);
    } catch (e) {
      // localStorage 不可用时静默失败
    }
  }

  // 恢复用户偏好
  loadReaderPrefs();

  // ---- 暴露方法到全局 ----
  window.openSettings = openSettings;
  window.closeSettings = closeSettings;
  window.openToc = openToc;
  window.closeToc = closeToc;
  window.setFontSize = setFontSize;
  window.setFontFamily = setFontFamily;
  window.setLineHeight = setLineHeight;
  window.setContentWidth = setContentWidth;
  window.setTheme = setTheme;
  window.navigateChapter = navigateChapter;
  window.goBack = goBack;
})();
